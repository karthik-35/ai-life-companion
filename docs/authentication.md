# Milestone 1B authentication and user isolation

Milestone 1A is the verified baseline at `4227657`. This document describes the
authentication layer introduced in Milestone 1B and retained by the current
[persistent chat implementation](chat.md). Full acceptance
requires the PostgreSQL and runtime gates in `docs/verification.md`.

## Identity and passwords

Registration validates a plain email address without DNS lookups. ASCII local parts
are supported; international domains are converted to IDNA. Surrounding whitespace
is removed and the complete address is case-folded. Provider-specific aliases such
as dots or plus addressing are not merged. The canonical email has both a unique
constraint and a database check requiring lowercase form.

Passwords contain 15–128 characters. Spaces are allowed, and passwords are never
trimmed or truncated. Argon2id uses 64 MiB, three iterations, parallelism two, a
16-byte random salt, and a 32-byte result. Four concurrent password operations per
worker bound hashing memory. Valid logins rehash outdated Argon2 parameters. A warmed
dummy hash ensures unknown accounts also perform Argon2 verification. See the
[argon2-cffi guidance](https://argon2-cffi.readthedocs.io/en/stable/howto.html).

Wrong passwords, unknown accounts, and inactive accounts receive the same 401
message. Duplicate registration returns a generic 409; this status can reveal an
existing account, so it is rate-limited. Passwords, session tokens, and their hashes
are not included in API errors or application logs. Configuration validation also
hides its input values. Validation responses omit rejected request bodies entirely.

## Server sessions and cookies

The backend generates 32 random bytes encoded as a 43-character URL-safe token.
Only its SHA-256 digest is stored in `user_sessions`; the raw value is sent in the
cookie. The session lookup requires an unrevoked row with a future expiry and an
active user. The database is authoritative on every protected request.

`GET /api/v1/auth/csrf` creates a 15-minute anonymous session when no usable session
exists. Its nullable user ID grants no authenticated access. Registration/login
revoke the previous session and issue a new authenticated token, preventing session
fixation. Authenticated sessions have an absolute 12-hour default lifetime, configurable
from one minute through seven days. Refreshing a page does not extend that lifetime.
Logout revokes the server record and deletes the cookie; replay is rejected.

| Mode | Cookie | Attributes |
| --- | --- | --- |
| Development/test | `alc_session` | HttpOnly, SameSite=Lax, Path=/, host-only |
| Production | `__Host-alc_session` | Secure, HttpOnly, SameSite=Lax, Path=/, host-only |

Production configuration requires HTTPS frontend origins and explicit non-example
database credentials. HTTPS/TLS termination is an operator responsibility. Local
HTTP cookies are for trusted local development only. Sessions survive application
restarts and work across workers because their state is in PostgreSQL.

See [OWASP session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).

## CSRF and browser transport

The frontend uses relative `/api/v1` requests with same-origin credentials through
Vite or nginx. It never reads or persists the session token in JavaScript,
localStorage, or sessionStorage. Session restoration calls `/auth/me`; focus/history
restoration revalidates the server session and private views are keyed by user ID.

Before every mutation, the client fetches a CSRF token. It is a domain-separated
HMAC-SHA256 derived from the raw HttpOnly session token, sent as JSON, and returned
as `X-CSRF-Token`. It is transient client state, not an authentication credential.
The server compares it in constant time against the token derived from the current
cookie, after validating that session against PostgreSQL. Login and registration
also require this anonymous-session binding; a token from another session fails.

Every state-changing request requires an exact allowed `Origin`. Cross-site Fetch
Metadata is rejected, including on CSRF bootstrap. Unknown/missing origins and
invalid/missing CSRF tokens receive the same sanitized 403. Authentication and
private-item responses use `Cache-Control: no-store` and `Vary: Cookie`.
CORS allows explicit origins and headers but does not enable cross-origin credential
sharing. This milestone supports a same-origin frontend/API deployment.

See [OWASP CSRF guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).

## Shared rate limits and trusted proxies

Atomic PostgreSQL upserts maintain fixed-window counters shared by every worker.
Counters are committed before password verification/account changes, so failed
requests and application restarts do not reset attempts. The request connection is
reused, avoiding a second pooled connection while one is already held.

| Operation | Default limit |
| --- | --- |
| Login by client IP | 30 attempts / five minutes |
| Login by canonical email | 10 attempts / five minutes |
| Registration by IP and canonical email | 5 attempts / hour |
| Anonymous session creation by IP | 60 attempts / five minutes |

Subjects are stored as digest keys. Limits return 429 with `Retry-After`. Fixed
windows may permit bursts around a window boundary; this is not a distributed bot
mitigation service. The configured IP/account limits still apply to each request.

Uvicorn proxy-header rewriting is disabled. `AUTH_TRUSTED_PROXIES` defaults to an
empty IP/CIDR allowlist. Only a connection from an explicitly trusted address can
provide a forwarded chain; the first untrusted hop from the right supplies the
client address. Malformed chains fall back to the direct peer. nginx overwrites
incoming `X-Forwarded-For` with its peer address, preventing a caller from preserving
a forged header through that proxy. Configure exact frontend/edge proxy addresses
and trusted forwarding at each hop for production; otherwise limits conservatively
apply to the proxy's shared address. Default-route trust entries are rejected.

## User isolation

`CurrentUser` verifies the cookie-backed session. `UserOwned` and `owned_query`
provide a reusable ownership pattern. Every example item query combines owner ID
from the authenticated user with the requested item ID before reading or mutating.
The caller cannot supply or change ownership. List results are owner-scoped and
bounded to at most 100 items. Foreign and nonexistent IDs both return the same 404.

This is application-level authorization, not PostgreSQL row-level security. Database
credentials/administrative access are trusted. New owned resources must use the
same pattern and add cross-user tests for all verbs. The example resource stores
short workspace labels and does not implement AI memory or conversations.

## Database and maintenance

Migration `0003_auth_and_user_isolation` adds `users`, `user_sessions`,
`auth_rate_limits`, and `workspace_items`. It supplies normalized-email and token
digest uniqueness, cascading user foreign keys, nonempty labels, positive counters,
expiration indexes, and an owner/creation-order index. Downgrade drops only these
four tables and their data; backups/review are required before a live rollback.
No existing volume, 1A metadata, or pgvector extension is removed.

Schedule `make auth-prune` using deployment operations. It deletes expired sessions,
sessions revoked at least a day earlier, and expired rate buckets. Active sessions,
users, and items are preserved. No automatic account deletion is introduced.

## Security assumptions and scope

- Production requires HTTPS, a dedicated trusted host, protected database backups,
  and least-privilege runtime database access. The supplied Compose stack is local.
- Do not enable request-body, Cookie header, SQL parameter, or SQL result-row debug
  logging for authentication. No password/token material belongs in telemetry.
- CSRF does not protect against same-origin script compromise or stolen cookies.
  Session lifetimes and revocation limit reuse; no token is exposed in URLs.
- Email validation does not prove mailbox ownership. Email verification, reset/
  recovery, breached-password screening, and MFA are outside this milestone.
- Login/register can switch the current session but never transfer item ownership.
  Changing a password through a future recovery flow must also revoke old sessions.
- Authentication uses opaque server sessions, not JWT or OAuth. Chat is implemented
  separately; memory, voice, and agents are not implemented.

## Acceptance

Run `make install` and `make verify`. PostgreSQL integration tests cover real
registration/login, storage, cookies, revocation, expiry, CSRF, rate persistence,
hash upgrades, migration rollback/model agreement, metadata cleanup, and cross-user
read/update/delete/mass-assignment attempts. No SQLite substitute is used.

Frontend tests cover registration, login, restoration/retry, errors/rate limiting,
logout, expiry, account revalidation, and private-item flows. `make smoke-auth`
checks anonymous protected-route behavior and an actual cookie/CSRF round trip
through the running API and nginx, using random invalid credentials and creating
no accounts. It leaves short-lived anonymous sessions/rate metadata for pruning.
Vite proxy verification includes the same HTTP checks using the configured frontend
origin on its temporary test transport port. Each verify run contributes three
failed-login attempts to development IP limits; respect `Retry-After` if repeated.

All required live checks and the PostgreSQL suite must pass before Git delivery.
