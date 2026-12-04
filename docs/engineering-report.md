# ALC engineering report

The subsequent host-style portfolio review and its validation results are recorded
in [the repository review](portfolio-review.md). The milestone records below retain
their original dates and test counts.

## Current milestone — 1C: persistent AI chat and provider integration

**Status: VERIFIED.** The complete `make verify` workflow executed successfully
in this session on 2026-11-17, including PostgreSQL, Docker, real database outage/
recovery, and Chromium desktop/mobile chat acceptance. This is fresh executed
verification, not a reuse of Milestone 1B's host-reported results. The starting
branch was clean `main` at verified/pushed baseline `1d80cdf`.

### Implemented features and boundaries

- Authenticated conversation creation, owner-scoped listing/opening/history,
  rename/delete, and JSON or progressive NDJSON message responses.
- Configurable OpenAI Responses API and local Ollama chat adapters behind an async
  provider protocol; backend-only secret configuration, model allowlists, bounded
  connections/time/output, sanitized errors, and no automatic paid retries.
- A responsive companion UI with conversation sidebar, new chat, model selection,
  plain-text messages, progressive replies, stop/retry, earlier-history pagination,
  rename/delete confirmation, loading/error states, and provider privacy copy.
- Atomic persistence of completed user/assistant pairs, durable request UUIDs,
  input digests, fenced attempt leases, safe completed replay, crash/timeout cleanup,
  shared active-request quotas, and bounded recent context. DB connections are
  released while waiting for provider output.
- Existing registration, login/logout, session restoration/revalidation, CSRF,
  cookie handling, health/readiness, and private workspace items are preserved.
  The prior workspace remains available from the chat sidebar.
- Authentication on every chat route, ownership scoped before ID lookups, unknown
  ownership/role fields rejected, a 64 KiB body cap, input/output/storage/rate limits,
  and untrusted content rendered without executable HTML. Provider error bodies,
  keys, prompts, and answers are not logged.

No long-term memory, voice, journals, tools, agents, autonomous actions, or
Milestone 2 work was implemented. Provider configuration, privacy/cost guidance,
the complete API contract, and limits are in [chat documentation](chat.md).

### Database change

Revision `0004_persistent_chat`, following the preserved 0003 revision, adds:

| Table | Purpose |
| --- | --- |
| `conversations` | User-owned titles, provider/model, UTC creation/activity timestamps, owner/activity index |
| `chat_turns` | Conversation FK, unique conversation/request UUID, input digest, status, attempt fence, deadline, ordering index |
| `messages` | Turn FK, constrained user/assistant roles, content, provider/model, timestamps, unique turn/role |

Messages belong to conversations through their turn. Cascading foreign keys remove
turns/messages when a conversation is deleted. The migration adds no changes to
existing users, sessions, workspace items, pgvector, or named data volumes. Its
downgrade removes only chat tables/data. Live migration comparison, downgrade/
re-upgrade, auth preservation, and connection/app persistence tests passed.

### Actual final acceptance results

Final command: `make verify` — **exit 0**. Ignored full execution log:
`.cache/milestone-1c-delivery.log`.

| Suite/check | Actual result |
| --- | --- |
| Backend unit/security/provider tests | 85 passed; integration cases deliberately deselected by the unit target |
| Real PostgreSQL integration | 78 passed; none skipped |
| Frontend API contract | 13 passed |
| React authentication/chat and streaming client | 39 passed |
| Engineering tooling | 14 passed |
| Chromium desktop/mobile deterministic chat | 2 passed |
| **Unique cases** | **231 passed, 0 failed, 0 skipped** |
| Docker backend (Python 3.13) | 163 passed, repeating the unit + PostgreSQL suites |
| Docker frontend (Node 22) | 52 passed, repeating API + React/client suites |
| Python lint/format, ESLint, TypeScript, production build | Passed |
| Development/test PostgreSQL startup and all migrations | Passed |
| Healthy Compose startup | Passed; migration exited successfully |
| HTTP frontend/API/nginx smoke | All five checks passed |
| Authentication cookie/CSRF HTTP checks | Passed through direct API, nginx, and Vite |
| Vite development proxy | Passed |
| Real PostgreSQL outage/recovery | Passed; API stayed live and readiness recovered without API restart |

`make install` consumed the Python locks and ran actual `npm ci` successfully.
Python `pip check` passed. HTTPX was promoted from the existing development lock to
runtime with its existing version; baseline dependency versions were retained.
Playwright was added with a reviewed npm lock, and Chromium installation succeeded.
No paid AI API call was made. Both provider wire APIs were mocked in automated tests.

Critical acceptance exercises real HTTP delivery before completion and disconnect
cancellation before the provider deadline; simultaneous claims have one winner;
stale attempt completion is rejected; failed/interrupted retries save exactly one
pair. Browser tests register only in a temporary test-DB schema, verify progressive
text while generation is active, stop/retry, refresh/session restoration, history,
rename/delete/new chat/logout, no JavaScript errors, and desktop/mobile overflow.
Desktop/mobile screenshots were visually inspected. Cleanup stops only harness
processes and drops its schema; no development accounts or volumes are deleted.

### Defects found and corrected during verification

Provider transport initially buffered small chunks, delaying progressive delivery;
raw arriving chunks now pass immediately. Expanded OpenAPI/schema assertions were
updated for the added contract while preserving previous checks. Conversation
buttons received explicit accessible names. Mobile sidebar overflow and message/
composer layout were corrected through browser inspection. The two existing HTTP
checks expected the previous Foundation document title; they now require the new
companion title. Large escaped Unicode responses and title truncation at emoji
boundaries have explicit passing regression cases. Earlier failed runs were not
reported as successful acceptance; the complete final workflow passed afterwards.

### Security and delivery review

The existing Git history and private repository were preserved. GitHub CLI identity
was verified as `karthik-35`; `origin` is the expected private repository and remote
`main` initially matched `1d80cdf`. No author configuration or remote visibility was
changed. Source credential-pattern review found zero high-confidence matches.
`git check-ignore` confirmed private `.env`, caches, virtualenv, dependencies,
builds, and browser artifacts are ignored; tracked environment files are only the
local-only examples. Browser artifacts are also excluded from Docker build context.
All 45 staged files and the complete staged diff were reviewed before the
delivery commit; only intended Milestone 1C source, tests, configuration, and
documentation are included. No private configuration or generated artifacts are staged.

Delivery uses the authorized message:
`feat: add persistent AI chat and provider integration`. The delivery response
records the resulting hash, push outcome, and remote comparison. Commit and push
follow successful verification and staged review. No Milestone 2 work follows
automatically.

### Remaining limitations and launch

Live external OpenAI inference and a downloaded Ollama model were not exercised;
acceptance uses provider wire mocks and the deterministic local provider. Real use
requires a valid backend OpenAI key or a reachable Ollama server/installed model.
Context is character/message bounded, not exact tokenizer accounting. Failed drafts
are transient; completed history is durable. PostgreSQL messages/backups are
plaintext under database access controls; provider cancellation cannot guarantee
remote computation/billing stops or erase external records. See `docs/chat.md`.

```sh
make up
# Open http://localhost:5173; register/sign in, choose a configured model, send a message.
make test-chat
```

For a no-cost local UI demo, set `CHAT_ENABLE_MOCK=true` and
`CHAT_DEFAULT_PROVIDER=mock` in the ignored `.env`, then run `make up` and select
`mock · deterministic`. Production rejects mock mode. For acceptance on a new Mac:
`make install && make install-chat-browser && make verify`.

---

## Historical milestone — 1B: authentication and user isolation

**Status: VERIFIED by the user's successful regular-Mac-terminal `make verify`
run, reported on 2026-11-12.** All required automated and runtime acceptance gates
passed. Git delivery is recorded separately below; verification does not imply a
successful push. Milestone 1A is the verified, pushed baseline at `4227657`. The
older blocked Codex and 1A investigation records are historical and do not describe
the final host verification outcome.

### Successful host acceptance — 2026-11-12

The user ran `make verify` in the regular Mac terminal and reported that all checks
passed. These are host-reported results, not a new Docker run inside Codex.

| Suite/check | Successful host result |
| --- | --- |
| Backend unit/security tests | 58 passed |
| PostgreSQL integration tests | 42 passed, including authentication/isolation and the foundation/pgvector cases |
| Frontend API tests | 13 passed |
| React component/authentication tests | 20 passed |
| Engineering workflow tests | 14 passed |
| **Unique standard + PostgreSQL tests** | **147 passed** |
| Docker backend | 100 passed: the same 58 unit + 42 PostgreSQL cases |
| Docker frontend | 33 passed: the same 13 API + 20 React cases |
| Python/frontend lint, formatting, TypeScript, production build | Passed as part of the completed `make verify` pipeline |
| Development/test PostgreSQL and database migrations | Passed |
| Authentication HTTP smoke | Passed |
| API, frontend/nginx, and Vite proxy checks | Passed |
| Actual database failure and recovery | Passed |

Docker's 100 + 33 passes repeat the corresponding suites in containers; they are
not additional unique tests beyond 147. The integration suite includes migration
upgrade/rollback/model agreement, password storage/rehash, session expiry/revocation,
CSRF/rate limiting, and cross-user authorization tests. The user's successful host
run resolves the previous required database and live-runtime verification blockers.
No implementation changes were made during delivery finalization; only this report
and the verification record were updated after that run.

### Implemented behavior

- Validated, canonical, unique email accounts with 15–128 character passwords;
  salted Argon2id hashing, bounded hashing concurrency, and rehash on valid login.
- PostgreSQL-backed opaque sessions with digest-only storage, absolute expiration,
  rotation/revocation, logout, current-user lookup, and protected dependencies.
- Host-only HttpOnly/SameSite cookies; production uses Secure and `__Host-` cookies,
  explicit HTTPS origins, and explicit non-example database configuration.
- Session-bound HMAC CSRF tokens, exact Origin checks, Fetch Metadata checks, and
  shared persistent IP/account rate counters with `Retry-After` responses.
- Sanitized errors without credential-bearing request bodies, no authentication
  material in application logs, and no-store responses for private/auth endpoints.
- An owner-scoped workspace-label resource with list/create/read/update/delete,
  forbidden ownership assignment, and indistinguishable foreign/missing IDs.
- Registration/login UI, protected shell/navigation, refresh restoration, focus/
  history revalidation, error/retry/logout states, and private-item UI. Session
  tokens are never stored in browser localStorage/sessionStorage.
- An authentication-metadata pruning command and cookie/CSRF HTTP smoke checks
  for the API, nginx, and Vite transports. CI retains every foundation gate.

No chat, memory, voice, journal, agent, or Milestone 1C feature was added.
See [authentication architecture](authentication.md) for security assumptions,
proxy trust, rate windows, operational cleanup, and deployment limitations.

### Database change

`0003_auth_and_user_isolation`, following `0002_enable_pgvector`, adds `users`,
`user_sessions`, `auth_rate_limits`, and `workspace_items`. Unique/check constraints,
cascading foreign keys, expiry indexes, and the owner/order index match the models.
Its downgrade removes only these four tables and their data. Existing foundation
tables, pgvector, Docker volumes, development port 5434, and test port 5435 remain
unchanged. Offline upgrade/downgrade SQL generation passed in Codex; live migration
and the integration rollback/re-upgrade checks passed in the user's host run.
Delivery finalization does not delete volumes or stop services.

### Earlier Codex validation — 2026-11-12 (superseded by host acceptance above)

`make verify` ran its complete `make check` phase successfully, then failed at
`make db` with Docker API socket permission denied:
`unix:///Users/karthikpullemla/.docker/run/docker.sock`. This is a restriction of
the Codex execution environment; it does not establish a host Docker failure.

| Check | Actual result |
| --- | --- |
| Backend unit/security tests | 58 passed; 42 integration cases deselected by the unit target |
| Frontend API contract tests | 13 passed |
| React dashboard/authentication tests | 20 passed |
| Engineering workflow tests | 14 passed |
| **Unique non-integration tests** | **105 passed; 0 failed; 0 skipped** |
| Python Ruff lint/format | Passed; 31 Python files formatted |
| Frontend ESLint and TypeScript | Passed |
| Frontend production build | Passed |
| Frontend coverage command | Passed: 13 API + 20 UI tests repeated; 93.08% lines, 86.59% branches |
| Compose test-profile configuration | `docker compose --profile test config --quiet` passed |
| Installed Python dependencies | `pip check` passed |
| Python compilation | Passed |
| Alembic offline upgrade/downgrade SQL | Passed; SQL generation only |
| Diff whitespace and ignore checks | Passed |
| PostgreSQL integration target | Blocked at test-DB startup by Docker socket permissions; **42 cases unexecuted** |
| Clean Python lock installation | Blocked: offline cache lacks the pinned Ruff wheel; download unavailable here |

The frontend coverage rerun is not counted as additional unique tests. The 42
PostgreSQL cases include all 12 foundation cases and 30 authentication/isolation
cases. At that point no PostgreSQL case had passed in Codex or been replaced by
SQLite. Existing assertions were preserved; expected route/table inventories
include the new schema.

Commands executed include `make verify` (and its lint, typecheck, backend/frontend/
workflow test and build subtargets), `make test-integration`,
`cd frontend && npm run test:coverage`, `docker compose --profile test config --quiet`,
`.venv/bin/python -m pip check`, Python compilation, Alembic offline SQL generation,
`git diff --check`, Git status/log/remote inspection, and `git check-ignore`.
The verify log is `.local/validation/milestone-1b-verify.log` (ignored, owner-only).

Normal `make lock-backend` could not reach PyPI from this execution environment.
Both locks were instead resolved with uv from existing cached distributions,
retaining all baseline package versions/markers and adding only the six Argon2/
email-validation packages. These new dependencies were installed in the working
environment and exercised by the unit tests. A separate clean offline installation
could not complete because Ruff was not cached; this is not recorded as a passing
reproducibility check. The frontend dependency manifest/lock were unchanged.

### Changed project files

- Backend: `app/auth.py`, `app/security.py`, `app/errors.py`, `app/items.py`,
  `app/maintenance.py`, `app/config.py`, `app/main.py`, `app/models.py`,
  `migrations/versions/0003_auth_and_user_isolation.py`, `pyproject.toml`,
  `requirements.lock`, `requirements-dev.lock`, and `Dockerfile`.
- Backend tests: `tests/test_security.py`, `tests/test_auth_postgres.py`,
  `tests/conftest.py`, `tests/test_health.py`, and `tests/test_postgres.py`.
- Frontend: `src/AuthApp.tsx`, `src/AuthApp.test.tsx`, `src/PrivateItems.tsx`,
  `src/auth-api.ts`, `src/auth.css`, `src/App.tsx`, `src/main.tsx`,
  `vite.config.ts`, and `nginx.conf`.
- Infrastructure/workflow: `.env.example`, `compose.yaml`, `Makefile`,
  `.github/workflows/ci.yml`, `scripts/smoke_auth.py`,
  `scripts/check_vite_proxy.py`, and `AGENTS.md`.
- Documentation: `README.md`, `docs/authentication.md`, `docs/architecture.md`,
  `docs/verification.md`, `docs/git-workflow.md`, and this report.

Paths in the backend/frontend groups are relative to those directories. Local
environment files were not modified. Existing private credentials were preserved.

### Security and Git review

Reviewed the candidate file inventory and changes; a high-confidence private-key/
credential-pattern scan of 76 project files found no matches. No journal data,
local databases, caches, build outputs, or unrelated personal files are candidates.
`git check-ignore` confirms `.env`, `.env.test`, virtual environments, caches,
`.local`, node_modules, dist, data/journals, private-key and database files are
ignored. The only tracked environment files are the two safe examples. Public
local/test fixture passwords are deliberately examples, not deployed credentials.
The finalization review again checked all 76 project files and the 40 milestone
candidates, found no credential-pattern matches or unsafe paths/symlinks, and
confirmed the ignore rules. `git diff --check` passed. A staged review is still
required on the host because Codex cannot write the Git index.

Branch is `main`; HEAD remains `4227657`. Origin fetch and push URLs are both
`https://github.com/karthik-35/ai-life-companion.git`. The index is empty; all 1B
changes remain unstaged/uncommitted. No remote write or history rewrite occurred.

### Git delivery and host fallback

The required acceptance checks have passed on the host. During finalization,
GitHub CLI 2.102.0 is installed, but `gh api user --jq .login` and repository lookup
cannot connect to `api.github.com` from Codex. The configured fetch/push origin and
local branch are correct; authenticated identity, remote visibility/history, and
remote HEAD cannot be freshly confirmed here. No remote mutation is attempted
without the required identity check.

Local staging was attempted with the reviewed project paths. Git returned:
`fatal: Unable to create '.git/index.lock': Operation not permitted`.
No files were staged and no commit was created; HEAD remains `4227657`. The
execution policy does not permit escalating these Git filesystem/network actions.
No push or local/remote hash-match claim is made.

Follow [the delivery workflow](git-workflow.md) in the regular Mac terminal:
verify the GitHub CLI identity is `karthik-35`, confirm the repository, fetch/review
remote history, and review the staged file list/diff for secrets. This finalization
does not require rerunning the already successful acceptance pipeline for doc-only
updates. Run the following preparation block in the regular Mac terminal. Its
checks stop if the account, repository, branch, or origin differs, or remote main
contains work absent from local HEAD; preserve and review that work before delivery.

```sh
(
set -eu
cd ~/Desktop/ai-life-companion
test "$(gh api user --jq .login)" = karthik-35
gh repo view karthik-35/ai-life-companion --json nameWithOwner,isPrivate,url,defaultBranchRef
test "$(git branch --show-current)" = main
test "$(git remote get-url --all origin)" = https://github.com/karthik-35/ai-life-companion.git
test "$(git remote get-url --push --all origin)" = https://github.com/karthik-35/ai-life-companion.git
git fetch origin
git merge-base --is-ancestor origin/main HEAD
git status --short --branch
git add -- .env.example .github/workflows/ci.yml AGENTS.md Makefile README.md compose.yaml backend frontend scripts docs
git diff --cached --check
git diff --cached --stat
git diff --cached
)
```

Inspect the staged diff above before running the delivery block below. It should
contain only the reviewed milestone files and no private environment files,
credentials, personal data, or generated outputs.

```sh
(
set -eu
cd ~/Desktop/ai-life-companion
test "$(gh api user --jq .login)" = karthik-35
test "$(git branch --show-current)" = main
git commit -m "feat: add secure authentication and user isolation"
git push origin main
alc_local_commit=$(git rev-parse HEAD)
alc_remote_commit=$(git ls-remote origin refs/heads/main | cut -f1)
printf 'Local: %s\nRemote: %s\n' "$alc_local_commit" "$alc_remote_commit"
test "$alc_local_commit" = "$alc_remote_commit"
git status --short --branch
git log -1 --oneline
git remote -v
)
```

The local and remote hashes must match before delivery is reported complete.
GitHub delivery remains pending while access is blocked; the software acceptance
status remains VERIFIED based on the host run. Do not force-push. Stop after 1B.

---

## Historical Milestone 1A investigation records

These are preserved for provenance. The user subsequently completed verification
and pushed 1A at `4227657`; historical NOT VERIFIED statements below are superseded
for that baseline, and do not constitute current 1B results.

## Current focused update — pgvector operator resolution in isolated tests

**Milestone 1A remains NOT VERIFIED; no commit or push was performed.**

The cause is confirmed from the fixture and reported database error:
`backend/tests/conftest.py` deliberately sets `search_path` to one unique
`alc_test_*` schema, excluding `public`. Qualifying the operands as `public.vector`
does not qualify the separate operator lookup. PostgreSQL documents explicit
operator qualification as `OPERATOR(schema.operatorname)` in its
[operator syntax reference](https://www.postgresql.org/docs/17/sql-expressions.html).

The migration explicitly installs pgvector in `public`, and the pinned upstream
[pgvector SQL definition](https://raw.githubusercontent.com/pgvector/pgvector/v0.8.7/sql/vector.sql)
defines `<->(vector,vector)` using `l2_distance`. Live catalog inspection was
attempted against the configured isolated test database but returned an
`OperationalError`; its actual installed schema/operator could not be re-read here.

### Targeted correction

Only `backend/tests/test_postgres.py` and this report were modified in this task.
The corrected SQL is:

```sql
SELECT '[1,2,3]'::public.vector
       OPERATOR(public.<->)
       '[1,2,4]'::public.vector
```

The numerical assertion remains `pytest.approx(1.0)`. The same test now also checks
the extension's actual catalog schema is `public`, `public` is excluded from the
active search path, and the typed `public.<->(public.vector,public.vector)` operator
exists. These checks execute against PostgreSQL when the integration suite runs.
They have not been claimed as passing in the sandbox.

The isolated schema, connection configuration, per-test cleanup, and all production
code remain unchanged. The test was neither skipped nor weakened. Searches of
backend and verification SQL found no other unqualified pgvector distance operators
or extension calls requiring a production correction. Built-in catalog functions
remain available through PostgreSQL's implicit `pg_catalog` lookup.

### Actual validation results

`make verify` was executed after the correction. Its `make check` phase passed:

| Suite/check | Result |
| --- | --- |
| Backend unit tests | 28 passed; 12 integration tests deselected by the unit target |
| Frontend API client tests | 13 passed |
| React component tests | 8 passed |
| Engineering workflow tests | 14 passed |
| Python lint and formatting | Passed |
| Frontend lint and TypeScript | Passed |
| Frontend production build | Passed |

**63 non-integration tests passed here, with no executed test failures.**
Verification then stopped at `make db` because Docker socket access was denied.
No corrected PostgreSQL integration result is claimed. The user's pre-correction
host run reported 11 of 12 integration tests passed, with this operator test failing;
that is historical host evidence, not a passing result for the corrected query.

The current log is `.local/validation/pgvector-operator-verify.log` (ignored,
owner-only permissions). Remaining acceptance checks are the full PostgreSQL/
pgvector integration suite, Docker test suites, stack startup, live API liveness/
readiness, production frontend proxy, Vite proxy, and real database failure/recovery.

Run the complete acceptance pipeline in the regular Mac terminal:

```sh
cd ~/Desktop/ai-life-companion
make verify
```

The integration test will confirm the catalog schema/operator and the distance
result while keeping `public` outside the fixture's search path. GitHub delivery
remains blocked until this pipeline and every required runtime check pass.

The older records below retain prior observations and are superseded by this update.

---

## Current focused update — isolated test database port

**Milestone 1A is NOT VERIFIED and is not ready for its first commit/push.**
The isolated test port configuration is corrected and all accessible checks pass.
Docker and local socket restrictions still prevent runtime acceptance here.

### Root cause and ports

The isolated test service published a fixed host port 5433, and the Makefile
independently hardcoded the same port in a connection URL. Another Docker listener
already owns `127.0.0.1:5433`; the ALC test service cannot bind it. Read-only port
inspection found no listener on 5435, so the isolated test default is now **5435**.
The configured root `.env` now contains `TEST_POSTGRES_PORT=5435`.

| Connection | Current configuration |
| --- | --- |
| Development host database | `127.0.0.1:5434`, unchanged |
| Isolated test host database | `127.0.0.1:5435`, configurable with `TEST_POSTGRES_PORT` |
| API and migrations in Docker | `db:5432`, unchanged |
| Tests in Docker | `test-db:5432`, unchanged |

The host integration target now derives its connection from the resolved Compose
test service. Port overrides, test username/password, and test database name are
taken together from that service. The runner does not use development credentials
or the caller's development URL. Credentials go only into pytest's environment,
not its command line or the runner's status output. Direct pytest invocations can
still set `TEST_DATABASE_URL` explicitly for a separately managed test database.

No unrelated service was stopped, no volume was deleted, and the development
`postgres_data` mapping and database credentials are unchanged. `.env.test` was
absent and was not created. The existing private development URL was preserved.

### Files changed in this task

- `compose.yaml`: configurable isolated test publication, default 5435.
- `Makefile`: host integration target calls the Compose-aware connection runner.
- `.env.example`: documents the independent test port without new development credentials.
- `.env.test.example`: test port and safe direct-pytest example now use 5435.
- `.env` (ignored/private): only `TEST_POSTGRES_PORT=5435` added.
- `scripts/run_integration_tests.py`: resolves the isolated test connection and launches pytest.
- `scripts/tests/test_integration_runner.py`: eight meaningful regression cases.
- `README.md`, `docs/architecture.md`, `docs/verification.md`, and this report:
  updated configuration, override behavior, and actual verification status.

The backend settings, PostgreSQL fixtures, recovery/proxy scripts, and CI PostgreSQL
service were inspected. They need no port edits: the backend stays on 5434 for host
development; fixtures consume the supplied test URL; container and CI connections
retain their isolated port 5432. Database separation and schema-per-test cleanup
remain intact.

### Configuration validation results

Resolved Compose configuration and backend/example settings passed assertions for:

- Development `5434 -> 5432` and isolated tests `5435 -> 5432`, on loopback only.
- Separate development and testing database identities.
- Host integration URL derived from the test service's resolved port and credentials.
- An explicit `TEST_POSTGRES_PORT=55435` override reaches the host runner while
  development remains on 5434. This was configuration validation, not a port bind.
- The root private configuration and test example agree on 5435.
- Internal container URLs still use `db:5432` and `test-db:5432`.
- The named development volume remains unchanged.

The new regression tests cover port overrides, isolation, credential escaping,
invalid/non-loopback publications, missing test service, and passing credentials
only through the child environment. They mock CLI execution and are not substitutes
for the required real PostgreSQL integration suite.

### Executed checks and actual counts

`make db`, `make migrate`, and `make verify` were attempted in that order.

| Check | Actual result in Codex |
| --- | --- |
| `make db` | Blocked: Docker API socket permission denied |
| `make migrate` | Blocked: local PostgreSQL socket connection denied |
| `make verify` | All of `make check` passed; then stopped at Docker database startup |
| Backend unit tests | **28 passed**; 12 integration tests deselected by the unit target |
| Frontend API client tests | **13 passed** |
| React component tests | **8 passed** |
| GitHub workflow safety tests | **6 passed** |
| New isolated integration-runner regression tests | **8 passed** |
| Python lint and formatting | Passed; 22 Python files formatted |
| Frontend lint and TypeScript | Passed |
| Frontend production build | Passed |

**63 distinct non-integration automated tests passed; no executed test failures.**
The standalone tooling run also passed all 14 tooling cases. The user's earlier
host run independently established successful development startup on 5434 and
successful Alembic migrations; these are host-reported results, not successful
runtime commands from this restricted execution environment.

New isolated test database startup, all 12 PostgreSQL integration cases, pgvector
distance calculations, Docker test suites, real HTTP liveness/readiness, nginx
and Vite proxy checks, and actual database failure/recovery remain unverified here.
The dependent Docker operations were not repeatedly retried after the access denial.
No skipped, deselected, mocked, or blocked integration result is counted as passing.

Private, ignored owner-only logs: `.local/validation/test-port-db.log`,
`test-port-migrate.log`, and `test-port-verify.log` in the same directory. Raw
migration diagnostics were withheld from tool output to protect connection details.

### Exact remaining host-terminal commands

```sh
cd ~/Desktop/ai-life-companion
make db && make migrate && make verify
```

`make verify` includes isolated test startup and the full PostgreSQL/pgvector
integration suite, Docker tests, full stack startup, API/production proxy smoke,
Vite proxy checks, and the existing real failure/recovery script. If a different
test port becomes necessary, set `TEST_POSTGRES_PORT` in the root `.env`, or use
`TEST_POSTGRES_PORT=55435 make verify`; the runner follows it automatically.
Commit and push remain blocked until every Milestone 1A acceptance gate passes.

The older records below retain prior observations, ports, and test counts and are
superseded by this current update.

---

## Earlier focused update — development PostgreSQL host-port conflict

**Configuration corrected; Milestone 1A remains NOT VERIFIED because database and
Docker runtime execution is blocked in this Codex environment. No commit or push.**

### Root cause and chosen ports

Read-only `lsof` inspection found an existing native PostgreSQL process listening
on both `127.0.0.1:5432` and `[::1]:5432`. A Docker process was also listening on
`127.0.0.1:5433`, which is the configured isolated test database port. No listener
was reported on 5434 at inspection time. The existing development default tried
to publish the ALC database on the already occupied 5432.

| Connection | Before | After |
| --- | --- | --- |
| Development PostgreSQL on host | `127.0.0.1:5432` | `127.0.0.1:5434` |
| Isolated test PostgreSQL on host | `127.0.0.1:5433` | Unchanged |
| API and migrations inside Docker | `db:5432` | Unchanged |
| Integration tests inside Docker | `test-db:5432` | Unchanged |

No unrelated service was stopped or modified. The Compose project name,
`postgres_data` volume, its mount path, database credentials, and internal ports
were preserved. No volume deletion was attempted.

### Files modified for this focused change

- `compose.yaml`: development host-port fallback changed to 5434.
- `.env.example`: development host port and host database URL changed together.
- `backend/app/config.py`: development URL fallback changed to port 5434.
- `.env` (private, ignored): changed only the development port and the URL port,
  preserving existing credentials and unrelated settings without printing them.
- `README.md`: updated port guidance and current verification/dependency status.
- `docs/architecture.md`: documented host versus container connections.
- `docs/verification.md`: documented independent development/test ports.
- `docs/engineering-report.md`: recorded this change and actual results.

The Makefile, Alembic environment, and integration-test configuration were reviewed.
They require no port change: host Alembic uses the backend Settings/root `.env`,
and the existing isolated integration target continues to use port 5433.

### Actual validation

Configuration assertions using resolved Compose JSON, backend Settings, and dotenv
parsing passed for all of the following, with credentials withheld:

- Development publication is `127.0.0.1:5434 -> 5432`.
- Test publication remains `127.0.0.1:5433 -> 5432`.
- Host runtime settings, fallback settings, and `.env.example` agree on 5434.
- API/migration container URLs remain `db:5432` and test containers use `test-db:5432`.
- The named development volume mapping is unchanged.

The requested Make targets were executed in order:

| Target | Actual result |
| --- | --- |
| `make db` | Blocked: permission denied accessing the Docker API socket |
| `make migrate` | Blocked: local database socket connection denied (`Operation not permitted`) |
| `make verify` | `make check` passed completely; then stopped at `make db` because Docker access was denied |

`make check`, executed through `make verify`, produced these current results:

| Check | Result |
| --- | --- |
| Backend unit tests | **28 passed**, 12 integration cases deselected by the unit target |
| Frontend API client tests | **13 passed**, 0 failed |
| React component tests | **8 passed**, 0 failed |
| GitHub workflow safety tests | **6 passed**, 0 failed |
| Python lint and formatting | Passed |
| Frontend lint | Passed |
| Frontend TypeScript checking | Passed |
| Frontend production build | Passed; Vite produced `frontend/dist` |

**55 automated tests passed in this execution environment.** This is independent
of the user's earlier successful host-terminal result. The 12 database integration
cases were not run and are not counted as passing. Live pgvector installation and
distance calculations, migrations, database health, API liveness/readiness over
HTTP, frontend proxies, Docker test suites, and actual database failure/recovery
remain unverified. Their existing checks remain required and were not weakened.

Private ignored logs: `.local/validation/port-conflict-migrate.log` and
`.local/validation/port-conflict-verify.log`. The migration log is not printed
because connection diagnostics can contain private configuration. Both logs are
restricted to the owner's read/write access.

### Exact remaining host-terminal commands

```sh
cd ~/Desktop/ai-life-companion
make db && make migrate && make verify
```

These targets preserve the named volume. `make verify` applies the required
migrations, runs the isolated PostgreSQL/pgvector integration and Docker suites,
starts the full stack, checks HTTP health/readiness and both frontend proxies, and
exercises the existing real database failure/recovery script. Stop and investigate
any failing gate. Do not commit or push until every required gate passes.

The older sections below are retained as historical records. Their missing
lockfiles, unavailable frontend tooling, and earlier test counts are superseded
by this focused update.

---

## Latest status — GitHub workflow and foundation follow-up

**Milestone 1A: NOT VERIFIED. No commit or push performed.**

The existing project was inspected and extended in place. The latest specification
now explicitly requires Tailwind, pgvector, reproducible locks, real runtime
failure/recovery, and verified GitHub delivery. No Milestone 1B work was started.

### GitHub and Git

| Item | Observed state |
| --- | --- |
| Working directory | `/Users/karthikpullemla/Desktop/ai-life-companion` |
| GitHub CLI | Installed: 2.102.0 |
| Authentication | `gh auth status` reported invalid authentication for configured `karthik-35`; `gh api user --jq .login` failed connecting to api.github.com. Authenticated identity could not be independently verified here. |
| Repository | No creation attempted; existence and visibility remain unconfirmed |
| Intended URL | https://github.com/karthik-35/ai-life-companion |
| Local initialization | `git init -b main` denied: `.git: Operation not permitted` |
| Local branch | Not created; intended initial branch is `main` |
| Remotes | None configured because initialization was denied |
| Commit hash | None |
| Push | Not attempted; milestone verification is incomplete |

`git status --short --branch`, `git log -1 --oneline`, and `git remote -v` were
all executed. Each returned:

```text
fatal: not a git repository (or any of the parent directories): .git
```

The global author identity exists and was read without alteration. Since the
directory has no Git metadata, all project files remain outside Git tracking;
there is no baseline commit, index, staged diff, or existing history to modify.

### Implementation changes

- Added the permanent engineering and commit/push policy in `AGENTS.md` and a
  reusable, documented GitHub setup helper. It verifies the exact username,
  preserves unrelated remotes, checks existence before private creation, never
  changes existing visibility, and never commits or pushes.
- Added six safety tests for account mismatch, network failure, unrelated origin,
  repository reuse, private creation after authenticated HTTP 404, and preservation
  of existing public visibility. These use mocked CLI responses and prove workflow
  behavior; they do not establish actual GitHub authentication or repository creation.
- Integrated Tailwind 4 through the Vite plugin, CSS import, and a React utility class.
- Switched development, test, and CI PostgreSQL images to
  `pgvector/pgvector:0.8.7-pg17-bookworm`.
- Preserved revision 0001 and added revision 0002 to enable pgvector on existing
  volumes. Readiness now also checks the extension. No memory tables were added.
- Added real pgvector integration coverage and a supplementary connection-failure
  integration case, plus a React database-recovery case.
- Added executable Vite proxy and real DB stop/restart acceptance checks, with
  cleanup/restoration, and wired them into `make verify` and CI.
- Separated lock generation from installation. npm/CI/images now require `npm ci`;
  Python lock generation resolves universal runtime/dev constraints before replacing
  either existing file. The existing runtime snapshot was retained after failure.

### Actual final test counts

| Suite | Passed | Failed | Skipped / blocked |
| --- | ---: | ---: | --- |
| Backend unit tests | 28 | 0 | 0 |
| GitHub setup safety tests | 6 | 0 | 0 |
| Frontend API contract tests | 13 | 0 | 0 |
| PostgreSQL/pgvector integration | 0 | 0 | 12 skipped: no accessible test database |
| React component tests | 0 | 0 | 8 not executed: Vitest unavailable |

**47 distinct tests passed.** Skipped/blocked cases are not counted as passing.
The final combined Python run reported **34 passed, 12 skipped**. Raw output is in
the ignored `.local/validation/milestone-1a-python.txt`.

### Commands executed and actual results

| Command | Result |
| --- | --- |
| `gh --version` | Passed; 2.102.0 |
| `gh auth status` | Failed authentication validation; configured account `karthik-35` |
| `gh api user --jq .login` | Blocked: cannot connect to api.github.com |
| `git init -b main` | Blocked: Git metadata creation denied |
| `UV_HTTP_RETRIES=0 UV_HTTP_TIMEOUT=10 make lock-backend` | Failed: PyPI DNS resolution denied; old runtime lock retained; no dev lock produced |
| `npm_config_fetch_retries=0 npm_config_fetch_timeout=10000 make lock-frontend` | Failed: npm DNS `ENOTFOUND`; no package-lock.json produced |
| `make install` | Stopped at missing Python dev lock; `.env` preserved |
| `make install-frontend` | Stopped at missing npm lock; no unlocked install attempted |
| `make test-backend test-tooling test-frontend-api` | Passed available suites; tooling suite subsequently expanded and all six passed in final Python run |
| `.venv/bin/python -m pytest backend/tests scripts/tests -v` | Final result: 34 passed, 12 skipped |
| `make check` | Python lint/format passed; stopped at missing frontend ESLint |
| `make typecheck` | Failed prerequisite: `tsc` missing |
| `make test-frontend` | 13 API tests passed; then stopped because `vitest` missing |
| `make build` | Failed prerequisite: `tsc` missing; no production artifact verified |
| `.venv/bin/ruff check --fix backend scripts` | Passed; formatting/import corrections applied |
| `.venv/bin/ruff format backend scripts` | Passed |
| `.venv/bin/ruff check backend scripts` | Passed |
| `.venv/bin/ruff format --check backend scripts` | Passed; 20 files formatted |
| `.venv/bin/python -m pip check` | Passed; no broken installed requirements |
| `.venv/bin/python -m compileall -q backend/app backend/migrations backend/tests scripts` | Passed |
| `cd backend && ../.venv/bin/alembic upgrade head --sql` | Passed, including pgvector extension SQL; not a live migration |
| `cd backend && ../.venv/bin/alembic downgrade 0002_enable_pgvector:base --sql` | Passed; shared extension deliberately retained |
| Cached `npm exec ... prettier --write` on changed frontend sources | Passed; parsing/formatting only |
| Cached `npm exec ... prettier --check 'frontend/**/*.{ts,tsx,js,mjs,json,css,html}'` | Passed; all matched frontend files formatted |
| `docker info --format '{{.ServerVersion}}'` | Blocked: Docker socket permission denied |
| `docker compose --profile test config --quiet` | Passed |
| `make -n verify` and `make help` | Passed; recipe inspection only, no runtime acceptance claimed |
| Git status/log/remotes | All three failed because initialization was denied |

The Docker, PyPI, npm, and GitHub restrictions are specific to this execution
environment. The user's independently working macOS Docker Engine and registries
were not diagnosed as broken. This session disables sandbox escalation; the earlier
native escalation request was rejected by that policy. Restrictions were not bypassed,
and the same blocked network/Docker operations were not repeatedly retried.

The following dependent gates were not reattempted after their prerequisites were
established as blocked: reproducible `npm ci`, `make db`, `make migrate`,
`make test-integration`, `make test-docker`, `make up`, `make smoke`,
`make test-vite-proxy`, `make test-recovery`, and complete `make verify`.
Database migration, startup, Vite connectivity, and real outage recovery remain
**unverified**, even though their source and offline SQL checks are present.

### Security review

Reviewed 57 project file candidates and their purpose. A high-confidence API-token,
AWS-access-key, and private-key pattern scan found zero matches. This is a bounded
source review, not a guarantee that no possible secret exists. Local `.env`, caches,
virtual environments, and generated/database artifacts were excluded. Example
credentials are clearly marked local-only. Ignore rules were expanded for keys,
local databases, journals/data, and credential directories.

No staging, commit, or push occurred. Git-index ignore behavior and the staged diff
cannot be reviewed until Git initialization is allowed; they remain mandatory
before any eventual commit. No personal journal data or unrelated personal files
were added to project source.

### Required host-side action

In a regular terminal with Git metadata, registry, Docker, and GitHub access:

```sh
cd ~/Desktop/ai-life-companion
gh auth status
gh api user --jq .login
# Only if authentication fails here:
# gh auth login --hostname github.com --web
# The username must be karthik-35.
make github-setup
make lock-backend
make lock-frontend
make install
make verify
```

If uv is missing, install uv before `make lock-backend`. After every required gate
passes, complete the remote-history and staged security review in
`docs/git-workflow.md`, then commit, push, and compare local and remote hashes.
Do not commit or push this working tree as a completed milestone before that point.

---

## Historical baseline record

The following retains the earlier baseline results. The latest status above
supersedes its original scope assumptions, test counts, and dependency workflow.

## Scope and assumptions

The initiating request required a frontend, backend, PostgreSQL infrastructure,
migrations, tests, Makefile, and documentation, with authentication, AI chat, and
memory excluded. It referred to a detailed specification that was not included.
The implementation therefore uses the documented React/TypeScript + FastAPI +
SQLAlchemy/Alembic + PostgreSQL baseline, pending any additional acceptance criteria.

## Implemented foundation

- Responsive React workspace with live service health, loading/error states,
  request cancellation, timeout, and refresh.
- Versioned FastAPI health/readiness API, OpenAPI, configuration validation,
  explicit CORS, request IDs, sanitized errors, and lifecycle-managed DB pooling.
- PostgreSQL development volume and separate disposable test database.
- Reversible Alembic foundation migration, with model/schema comparison tests.
- Unit and integration suites, Dockerfiles, startup dependencies, nginx proxy,
  Make targets, HTTP smoke checks, and GitHub Actions.
- Setup, configuration, migration, architecture, and verification documentation.

## Actual validation — November 12, 2026

**41 tests passed.** Another 10 PostgreSQL tests were explicitly skipped because
no test database could be started in this sandbox. The 7 React component tests
were authored but could not run because the required npm dependencies could not
be installed. The implementation is present; full milestone acceptance remains
unverified until the blocked runtime and frontend checks run.

| Check | Actual result |
| --- | --- |
| `python -m pytest backend/tests -v` | **28 passed, 10 skipped**, 0 failed, no warnings |
| `make test-frontend-api` | **13 passed**, 0 failed; executes the actual TypeScript API client |
| `ruff check backend scripts` | Passed |
| `ruff format --check backend scripts` | Passed |
| `python -m pip check` | No broken requirements found |
| Python compilation of app, migrations, tests, and scripts | Passed |
| Prettier parsing/formatting of frontend TS, TSX, JS, JSON, CSS, HTML | Passed; syntax/formatting only |
| `alembic upgrade head --sql` | Passed; generated PostgreSQL table, seed, and revision SQL |
| `alembic downgrade 0001_system_metadata:base --sql` | Passed; generated table removal and revision deletion SQL |
| `docker compose --profile test config --quiet` | Passed |
| Make recipe dry run | Passed |
| Frontend npm installation | Blocked: `getaddrinfo ENOTFOUND registry.npmjs.org` |
| Initial backend PyPI installation | Blocked: sandbox DNS resolution; subsequently installed runtime and test tools from local caches |
| `npm run test:ui` | Blocked: `vitest` unavailable; 7 component cases not executed |
| `make typecheck` | Blocked: `tsc` unavailable |
| `make build` | Blocked: `tsc` unavailable; no production build claimed |
| `make test-integration` | Blocked before test execution: Docker socket permission denied |
| `make test-docker` | Blocked: Docker buildx activity path write denied |
| Temporary native PostgreSQL fallback | Blocked during initialization: shared-memory creation denied (`shmget`, Operation not permitted) |
| `make smoke` | Blocked: local socket connection denied (`Operation not permitted`); no HTTP acceptance result claimed |
| Browser QA | Not run; frontend dependencies/runtime unavailable |

Backend verification used CPython **3.12.12**, pytest **9.1.1**, Ruff **0.14.4**,
FastAPI **0.143.0**, SQLAlchemy **2.0.44**, Alembic **1.20.1**, and psycopg **3.3.6**.
Frontend API tests used Node **25.1.0**. Docker and CI target Python 3.13 and Node
22; these image/runtime combinations still require execution. The host Docker CLI
reported 29.8.2 and Compose 5.6.0; daemon access was denied inside the sandbox.

The user independently verified Docker Engine and internet access in the normal
macOS terminal. The failures here describe **Codex sandbox restrictions** and do
not establish a problem with the host installation or internet connection.

An escalation request covering dependency installation and all main verification
commands was sent through Codex's command approval mechanism. The policy rejected
it because `sandbox_approval` is disabled. No user approval prompt could be shown;
there was no authorized route to run those commands outside the sandbox.

## Corrections and engineering decisions

Source review and executed checks led to formatting/import fixes, an alias for the
readiness JSON `schema` property to avoid a Pydantic collision, `finally`-based
engine disposal, explicit injected-engine ownership tests, cancellation cleanup,
stricter CORS validation, and rejection of contradictory HTTP/readiness payloads.

The API client's contract tests use Node's built-in test runner and TypeScript
stripping so they can run independently of the React test tooling. Component tests
remain in Vitest/jsdom. Neither suite substitutes SQLite or mocked results for
claimed PostgreSQL integration.

The backend runtime constraints were generated from cached distributions and are
applied to Docker, local installation, and CI. They capture the verified macOS
runtime versions; pip resolves any additional platform-specific requirements.
Frontend registry resolution was unavailable, so **no npm lockfile is fabricated**.
The first successful install generates it; installers use `npm ci` on later runs.

## Remaining verification

Run in an execution session that permits registry access and Docker socket access:

```sh
make install
make check
make test-integration
make test-docker
make up
make smoke
```

Commit the generated `frontend/package-lock.json`, then verify the UI in a real
browser at desktop and mobile widths. Review any additional Milestone 1A
acceptance criteria if the missing detailed specification is supplied.

## Verification boundaries

The detailed external Milestone 1A specification was unavailable. jsdom tests are
component tests, not full browser verification. Local development credentials are
for local use. The repository configures no external deployment.
