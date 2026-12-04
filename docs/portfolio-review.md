# Repository review for Summer 2027 SWE project search

Review date: December 4, 2026. Starting point: clean `main` at
`0850d63a714b8395ae8555965b86c421da14b87a`, tracking `origin/main`.
This review inspected the implementation, migrations, tests, Docker/Make setup,
tracked files and reachable Git history, plus read-only GitHub metadata and CI.
No commit, push, history rewrite, or repository visibility change is authorized
for this review. Local changes remain available for approval.

## Host's first 30–60 seconds

The original landing page established the stack and working chat, but led with
milestone hashes and lengthy setup/reference material. The generic companion name
and an inaccurate GitHub description made it easy to miss the backend work.
A host could reasonably read it as an AI wrapper before reaching the stronger evidence.

The reason to continue is concrete: the application handles duplicate sends,
interrupted streams, stale attempts, transaction boundaries, concurrent quota
checks, and private data access. These are inspectable decisions with failure tests,
not performance or deployment claims. The revised README puts those decisions,
source links, architecture, a deterministic workflow, test evidence, and limits first.

The strongest fit is backend engineering, APIs, databases, and reliability around
AI integration. The project demonstrates AI application engineering, not ML model
training or evaluation. It does not demonstrate agentic functionality. Shared
PostgreSQL coordination is relevant to reliable systems, but does not establish a
distributed deployment or proven scale. Make/Compose/test harnesses provide a
secondary developer-tooling story.

Suggested description:

> Authenticated AI chat with persistent PostgreSQL history, streaming OpenAI/Ollama
> adapters, and fenced, idempotent turn persistence. React + FastAPI.

## Accuracy audit before edits

| Claim | Source evidence and boundary |
| --- | --- |
| Long-term memory, voice, agents | Absent. GitHub's actual description and `scripts/setup_github.py` falsely advertised all three and called the application production-oriented. The README correctly excluded them. pgvector is installed/tested but unused by application features. |
| Persistent chat | Implemented by conversations, durable turn records, and completed message pairs. History is paginated and owner-scoped; failed drafts are not durable. |
| Streaming | Real POST fetch NDJSON between API/browser; OpenAI SSE and Ollama NDJSON are adapted upstream. Tests include real HTTP progressive delivery and disconnect cancellation, not just buffered TestClient responses. |
| Authentication | Argon2id passwords and database-backed opaque cookie sessions, not JWT. Expiry, rotation, revocation, CSRF, and cross-user isolation have PostgreSQL tests. No OAuth, MFA, email verification, or password recovery. |
| PostgreSQL | SQLAlchemy/psycopg and four explicit Alembic revisions. No SQLite substitute or startup `create_all`. pgvector distance checks verify infrastructure, not semantic memory. |
| Quotas | Shared fixed-window counters, per-user active generations/conversations, per-conversation message/turn bounds, and context/output/body/time limits. No dollar budget, exact tokenizer accounting, or global abuse protection. |
| Replay/idempotency | Unique conversation/request UUID plus input digest; completed retry replays a committed pair without another provider call. Failed retry can execute the provider again. This is not exactly-once external execution. |
| Request fencing/races | User and conversation row locks, attempt UUIDs, durable deadlines, and fenced completion/failure updates. Tests exercise simultaneous claims and stale takeover. |
| Browser/integration coverage | Real PostgreSQL schemas and actual Chromium desktop/mobile runs. Component tests mock API calls; browser runs use a deterministic echo provider. Neither proves live model inference. |
| AI integration | Implemented OpenAI Responses API and Ollama HTTP adapters with model allowlists and stream parsing. Transport contracts are tested with HTTPX mocks. Live external inference was not exercised in this review or the recorded 1C acceptance. |
| Recovery | Completed pairs commit atomically. Failure/cancellation cleanup plus lease expiry permits explicit retry after worker loss. Actual DB stop/restart checks pool recovery. No background resume, provider billing guarantee, HA, or production workload evidence. |

Additional stale text: the old README called the already pushed 1C milestone
ineligible for delivery; authentication documentation said no chat existed;
package metadata still described only authentication; Git workflow text still
presented 1C as pending. These have been corrected or clearly scoped as historical.
Historical validation records retain their dates and original counts.

**Remote metadata remains an outstanding action:** the repository is currently
PRIVATE and its existing GitHub description still contains the false claims.
The local creation helper now uses the suggested accurate description; it does
not update an existing repository. No remote metadata was changed.

## Architecture assessment

- `main.py` assembles a configurable/injectable FastAPI app, middleware, sanitized
  errors, request correlation IDs, CORS, and separate auth/items/chat/health routers.
- `auth.py` and `security.py` implement the session/CSRF boundary and atomic shared
  authentication rate counters. Password hashing concurrency is bounded per worker.
- `db.py` configures a bounded pool with pre-ping, connection/pool/statement timeouts,
  and hidden SQL parameters. `models.py` supplies ownership, indexes, constraints,
  and cascade relationships; routes own explicit transactions.
- `chat.py` claims a durable turn in a short transaction, releases its connection,
  streams via the provider protocol, then atomically saves the completed pair.
  Attempt fencing prevents a superseded worker from committing after takeover.
- `providers.py` handles OpenAI/Ollama wire formats behind one async interface.
  HTTP requests have connect/pool/overall bounds, redirects/environment proxies
  disabled, bounded frames/output, and sanitized upstream failures. There is no
  automatic paid retry or silent fallback to another provider.
- React separates authentication, chat, and workspace views/API clients. Streaming
  is abortable, partial text is visibly incomplete, and explicit retry preserves
  the request UUID. Text renders without HTML execution. Private views reset on
  logout, expiry, and account revalidation.
- Alembic runs as a separate startup prerequisite. Readiness checks DB reachability,
  revision heads, pgvector, foundation metadata and seed; it is not a full live
  schema audit. Integration tests compare the full model/migration schema.

The strongest review entry points are `backend/app/chat.py` and
`backend/tests/test_chat_postgres.py`: the implementation and tests let a host
inspect the same failure cases together. Locks and constraints provide the actual
coordination; no in-process dictionary is presented as cross-worker protection.

## Reliability and security findings

One correctness defect was reproduced and fixed: at the maximum number of turn
records, the claim path rejected an existing failed turn even though retry reused
its row. A new PostgreSQL regression test first failed with 409 instead of 200.
The fix applies the row cap only to new request IDs. The test also proves new IDs
remain blocked, the same row is reused, completed replay avoids another provider
call, and the completed-message cap still blocks another failed turn.

An additional npm audit reported nine affected development/tooling packages
(one critical, one high, seven moderate). These included Windows command injection
in [cross-spawn](https://github.com/advisories/GHSA-w3gc-668g-rf8f), resource exhaustion
in [ws](https://github.com/advisories/GHSA-37g9-w4hg-h9qr), and matching issues in
[minimatch](https://github.com/advisories/GHSA-c859-jr93-m5j4) propagated through
TypeScript ESLint. Compatible lockfile updates resolve these findings: cross-spawn
7.1.2, ws 8.23.1, and TypeScript ESLint 8.74.0 with minimatch 11.0.10. All 17
changed/added package entries are development-only; root dependency declarations
and production package versions are unchanged. `npm audit` then reported zero
findings. This is a point-in-time npm advisory check, not proof of universal safety.

The review found no obvious missing ownership check or exposed credential in the
inspected source. This is a bounded review, not a penetration-test certification.
Session tokens are random and only their digests are stored; cookies are HttpOnly,
SameSite, host-only, and Secure/`__Host-` in production. Trusted origins and CSRF
are required for mutations. CORS has exact origins and no cross-origin credentials.
Provider keys remain backend-only; responses and application logs sanitize input,
SQL and upstream errors. Default Compose services bind only loopback and application
containers run without root. Production rejects mock chat and example DB credentials.

A credential-pattern scan examined all 146 reachable historical file blobs and
found zero high-confidence token/private-key matches; no values were printed.
Only `.env.example` and `.env.test.example` are tracked environment files. Ignore
checks cover `.env`, virtualenv, caches, local validation, dependencies, build and
browser outputs. Such scanning cannot prove the absence of every possible secret.

Residual limits to present honestly:

- Messages and account emails persist in plaintext PostgreSQL/backups; administrators
  are trusted. No application-level encryption or automatic conversation retention
  policy exists. Delete cascades affect the live DB, not providers/backups.
- Session authorization is evaluated at request start; logout does not recall data
  already sent upstream or guarantee cancellation of in-flight provider work.
- Fixed-window counters can burst at boundaries. Proxy trust defaults to empty;
  proxied users can share an IP limit until trusted hops are configured explicitly.
- Account registration is local/open; limits do not prevent an attacker creating
  many identities. Public hosting would require operational abuse controls, TLS,
  backups, least-privilege DB roles, and monitoring. Making source public does not
  mean deploying the app publicly.
- Readiness is deliberately bounded, and quota/fencing tests are correctness tests,
  not capacity benchmarks, a chaos-testing platform, or multi-host deployment proof.

## Reproducibility and CI

A Docker-only demo needs Make and Docker Compose, not host Python/Node, AI keys,
or a downloaded model. `make env` preserves an existing private `.env` and named
volume. Normal installs consume the committed Python runtime/dev locks and npm
lock; dependency resolution/lock generation is separate. Host verification needs
Python 3.13 (used here and in Docker/CI), Node 22.12+, Chromium, and free local
ports. Linux browser installation needs OS libraries (`playwright install --with-deps chromium`).
Ollama is an external prerequisite for real local inference; Docker-to-host access
is OS/network dependent. No absolute developer-machine path is used in app setup;
old Desktop paths in historical workflow examples are illustrative, not required.

The existing Actions workflow already supplies real pgvector/PostgreSQL 17,
Python 3.13, Node 22, `npm ci`, lint/type/build/coverage tests, Compose startup,
proxy/auth checks, actual DB recovery, and Chromium with OS dependencies. CI needs
no repository secrets or paid credentials. No replacement CI was necessary.
The latest remote run at the starting commit passed all three jobs:
[Actions run 44158818178](https://github.com/karthik-35/ai-life-companion/actions/runs/44158818178).
Conditional failure-log collection was skipped on success; required tests were not.
Local changes have not been pushed, so there is no new remote CI result for them.

Tests are behavior-oriented: migration/model comparison, ownership for each verb,
revoked/expired sessions, shared rate limits, duplicate requests, concurrent claims,
fencing, atomic failure handling, bounded context, and real network/browser cases.
The browser suite is one broad workflow at two viewport sizes, not exhaustive
browser/security coverage. Upstream model quality, latency, cost, and availability
remain untested. Direct pytest without a configured test DB explicitly skips
integration; `make verify` supplies the database and does not substitute mocks/SQLite.

## Changes and validation

**Local verification: PASSED on December 4, 2026.** Final command:
`make verify PYTHON=python3.13` — exit 0, after the lockfile update and fresh `npm ci`.
The complete workflow also passed before the tooling updates. Raw local logs are
ignored at `.local/validation/portfolio-verify-final.log`; they are not repository artifacts.

| Suite | Final result |
| --- | --- |
| Backend unit/security/provider | 85 passed |
| Real PostgreSQL/pgvector integration | 79 passed |
| Frontend Node API contract | 13 passed |
| Vitest React/auth/chat/stream-client | 39 passed |
| Tooling safety | 14 passed |
| Chromium desktop/mobile | 2 passed |
| **Unique cases** | **232 passed, 0 failed, 0 skipped** |
| Docker backend | 164 passed; repeats unit + PostgreSQL cases |
| Docker frontend | 52 passed; repeats Node + Vitest cases |

Additional successful gates: Python lint/format, ESLint, TypeScript, production
frontend build, DB startup/migrations, healthy Compose startup, five HTTP smoke
checks, authentication/CSRF over API/nginx/Vite, Vite proxy, and real DB outage/
recovery without API restart. Both browser screenshots were visually inspected;
they contain synthetic test data, remain ignored, and were not added to the repo.
No live paid/external AI inference was run.

Reproducible installation: `make install PYTHON=python3.13` installed the locked
backend and ran `npm ci`; `make install-chat-browser` succeeded. After the security
lockfile update, `make install-frontend` ran `npm ci` again. `pip check` found no
broken requirements. `docker compose --profile test config --quiet`, local Markdown
link-target checks, and `git diff --check` passed. Final `npm audit --json` exited 0
with zero findings across all severity levels. npm still emits an ESLint 9 deprecation
notice; a major linter migration was outside this focused change.

The added regression test was first run against the old code and failed exactly
at the retry assertion (409 versus expected 200), then passed after the correction.
The first full verification attempt stopped at Ruff's formatting check for the
changed condition. Running Ruff on that file corrected the formatting; subsequent
complete workflows passed. No tests were weakened, skipped, disabled, or replaced.
Unit/integration marker deselection is the existing suite separation, not skipped
required coverage; all integration cases executed against PostgreSQL.

Final scope is 13 files:

| File | Change |
| --- | --- |
| `README.md` | Concise host landing page, source links, architecture/stack, honest demo/test evidence, limits, actual tree |
| `docs/development.md` (new) | Existing detailed setup/configuration/API/migration reference moved from README |
| `docs/portfolio-review.md` (new) | Full host review, evidence, findings, validation, and publication recommendation |
| `docs/authentication.md` | Remove stale claim that chat is absent; clarify retained authentication scope |
| `docs/chat.md` | Document retry behavior at the turn-record cap |
| `docs/verification.md` | Distinguish baseline results from this review |
| `docs/engineering-report.md` | Link current review while retaining historical records |
| `docs/git-workflow.md` | Record completed 1C delivery and the current no-commit/push instruction |
| `backend/app/chat.py` | Apply turn-row cap only to new request IDs |
| `backend/tests/test_chat_postgres.py` | Add meaningful cap/retry/replay regression test |
| `backend/pyproject.toml` | Update package description to implemented chat |
| `scripts/setup_github.py` | Replace unsupported feature claims in creation description |
| `frontend/package-lock.json` | Compatible development-tool security updates |

The only application behavior change is the corrected capped-turn retry path.
Existing rate, active-generation, completed-message, and new-record caps remain.
There are no new features, endpoints, migrations, production dependency updates,
or architectural rewrites. CI itself needed no edits and is ready to run these
changes after approval/push; remote success currently applies only to `0850d63`.

Candidate files and the complete diff were reviewed, with an empty staged diff.
No secrets, credentials, private user data, local environment files, generated test
outputs, or databases were added to the candidate changes. Development data and
private configuration were preserved. No unsupported implemented-feature claim
remains in the revised landing page/helper/reference docs; the unmodified remote
GitHub description remains the explicit exception. Git HEAD and remote main both
remain at `0850d63`; nothing was staged, committed, or pushed.

## Publication recommendation

Make this source repository public after reviewing/approving the diff and replacing
the inaccurate GitHub description. Lead with reliable authenticated chat and the
transaction/retry engineering. Do not position it as an agent system or ML research.
The implementation is technically substantial enough to invite deeper inspection.
A real-provider demo is optional; label the existing deterministic demo accurately.
Choose a license deliberately if you want to grant reuse rights; this review does
not add one. No commit, push, visibility, or repository-settings changes were made.
