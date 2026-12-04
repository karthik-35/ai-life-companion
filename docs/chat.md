# Milestone 1C: persistent AI chat

ALC supports authenticated, owner-scoped conversations using OpenAI or a configured
Ollama server. It adds no long-term memory, agents, tools, voice, journals, or
background actions. PostgreSQL remains the source of conversation history.

## Configure a provider

Run `make env`, then edit the ignored root `.env`. Restart the backend after changes:
`make up` for Docker, or restart `make dev-backend` for host development. Never put
keys in frontend variables, source files, screenshots, or commands saved in history.
Existing `.env` files are preserved; add the new variables yourself.

For OpenAI:

```dotenv
CHAT_DEFAULT_PROVIDER=openai
OPENAI_API_KEY=  # set your private key in .env; this blank example is not a credential
OPENAI_MODELS=["gpt-4.1-mini"]
```

Use a model your project can access that supports the Responses API and text
streaming. Models are an administrator-controlled JSON allowlist, not arbitrary
client URLs or model names. The first model is the default for a new conversation.
OpenAI is marked unconfigured in the UI when the backend key is empty. A missing
key or upstream failure returns a sanitized error and never switches providers.
The backend calls `POST https://api.openai.com/v1/responses` with `stream=true`,
`store=false`, a fixed companion instruction, and an output-token cap. No tools,
remote conversation store, background mode, or automatic paid retries are enabled.
See the [Responses API reference](https://developers.openai.com/api/reference/resources/responses/methods/create)
and [streaming guide](https://developers.openai.com/api/docs/guides/streaming-responses).

For local Ollama, install/start Ollama, then explicitly download a model:

```sh
ollama pull llama3.2
ollama serve  # only if Ollama is not already running
```

```dotenv
CHAT_DEFAULT_PROVIDER=ollama
OLLAMA_MODELS=["llama3.2"]
# Docker Desktop backend -> Ollama on the Mac:
OLLAMA_BASE_URL=http://host.docker.internal:11434
# For make dev-backend instead, use http://localhost:11434
```

The configured server must be reachable from the backend's network namespace.
ALC does not start Ollama, pull models, or alter its listen address. Host-only
Ollama may require a deliberate bind/network change for Docker Desktop access;
keep it on a trusted network. Linux Docker users must configure an appropriate
host gateway or reachable local server address. The backend uses Ollama's documented
[`POST /api/chat`](https://docs.ollama.com/api/chat), newline-delimited JSON
[streaming](https://docs.ollama.com/api/streaming), and `options.num_predict`.
A missing/unloaded model or unreachable server leaves the conversation retryable.

The two adapters use locked HTTPX with TLS verification, no redirects, no inherited
HTTP proxy environment, five-second connect/pool timeouts, and a bounded overall
request lifetime. `Provider.stream(messages, model)` is the extension boundary.
Add adapters and their allowlists deliberately; frontend callers cannot supply a
server URL, system instruction, message role, or tool configuration.

## Costs and privacy

OpenAI requests incur API charges based on the selected model and token usage;
ChatGPT subscriptions do not configure this application's API billing. Check
[current pricing](https://developers.openai.com/api/docs/pricing) and set project billing controls
before using a paid model. Context is resent on each turn. Retries after failed or
interrupted generations can incur additional charges even when nothing was saved.
Completed retries replay local results without another provider request.

The selected provider receives the current message and bounded recent history.
`store=false` avoids requesting OpenAI response storage; it is not a guarantee of
zero retention. Review [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data).
Ollama requests go to the administrator's configured server; running an already
installed local model on your own machine avoids sending those prompts to OpenAI.
ALC cannot guarantee the behavior of an independently configured Ollama server or
model. Local inference consumes hardware, memory, electricity, and download space.

PostgreSQL stores completed messages as plaintext protected by existing session and
ownership checks, not end-to-end encryption. Administrators and database backups
can access them. Deletion cascades through turns and messages in the live database;
it cannot erase external provider records or existing backups. The app never logs
prompts, answers, authorization headers, provider error bodies, or API keys. Keep
SQL parameter logging, network payload tracing, and debug logging disabled in
production. Provider/model metadata is public to the signed-in account, never keys.

## API contract

All routes are under `/api/v1/conversations` and require an active authenticated
cookie session. Every mutation additionally requires the existing trusted `Origin`
and session-bound `X-CSRF-Token`. Responses are `Cache-Control: no-store`; foreign
IDs and missing IDs produce the same 404.

| Method and path | Contract |
| --- | --- |
| `GET /providers` | `{default_provider,message_max_chars,providers:[{id,models,configured}]}`; configuration only, no network probe |
| `POST /` | `{title?,provider?,model?}` -> 201 conversation; defaults to configured provider/first model |
| `GET /?limit=50&offset=0` | Owner's conversation array, newest activity first; limit 1–100, offset 0–1000 |
| `GET /{id}` | Conversation ID, title, provider, model, UTC creation/update timestamps |
| `PATCH /{id}` | `{title}` -> renamed conversation; 1–120 nonblank characters |
| `DELETE /{id}` | 204; cascades completed messages and turn records |
| `GET /{id}/messages?limit=25&before={turn_id}` | `{messages,has_more,next_before}`; chronological complete turns, latest page by default; limit 1–50 turns |
| `POST /{id}/messages` | `{request_id: UUID,content: string,stream?: boolean}`; default streaming |

Use the paths without a trailing slash in clients. Conversation provider and model
are fixed at creation so saved history retains its provenance. A message includes
ID, turn ID, role (`user` or `assistant`), content, provider/model, and UTC timestamp.
History cursors are conversation-scoped. Read older pages using `next_before`.
OpenAPI documents JSON inputs, JSON completion output, and the streaming media type.

Streaming is a **POST fetch response**, `application/x-ndjson`, one JSON event per
newline. It is not an EventSource connection:

```json
{"type":"delta","text":"Hello"}
{"type":"delta","text":" there."}
```

The terminal `done` event contains `{type:"done",request_id,user_message,assistant_message}`.
Only `done` confirms a committed pair. A completed retry returns just `done`.
An in-stream failure terminates with `{type:"error",code,message}`; HTTP status
remains 200 because headers were sent. A dropped connection without `done` is also
incomplete. `stream=false` returns the same `done` JSON or a sanitized HTTP 503.
Validation, authentication, CSRF, ownership, conflict, and rate errors before
streaming use the existing `{error:{code,message}}` HTTP envelope.

## Persistence, retries, and cancellation

Each send uses a client-generated UUID scoped to its conversation. Reuse **both the
UUID and original content** on retry. Reusing a UUID with different text returns
409. Retrying a completed turn replays its exact saved pair without calling AI.
The browser keeps the pending UUID in memory, offers Retry message and Check saved
chat, and never automatically issues a paid retry with a new UUID.

A shared PostgreSQL user lock serializes claims and checks active-request quotas.
Only one generation may be active in a conversation. A durable turn row records
an input digest, status, attempt UUID, and deadline lease; partial text is not
stored. The provider receives only complete history pairs plus the current user
message. Both completed messages and conversation activity commit atomically.
A unique `(conversation_id, request_id)` and `(turn_id, role)` protect idempotency.

Errors, timeout, Stop reply, and disconnect close the provider stream and mark the
attempt failed. If a worker crashes or cleanup cannot reach PostgreSQL, its lease
expires after the generation deadline plus ten seconds. Retrying while it is
active returns 409; wait and retry the same UUID. Each retry changes the attempt
UUID, fencing a stale worker from saving after takeover. Aborting after a commit
can lose the terminal event, so retrying that UUID or reopening saved history is
the safe way to recover. Provider-side computation/charges can outlive a network
cancellation. A failed draft is not durable across a browser reload; completed
history is durable. No background request resumes after an application restart.

## Resource limits and security

| Setting | Default | Bound/purpose |
| --- | --- | --- |
| `CHAT_TIMEOUT_SECONDS` | 90 | 1–180 seconds for generation, including persistence |
| `CHAT_CONTEXT_MESSAGES` | 20 | 2–100 recent messages, rounded down to whole pairs |
| `CHAT_CONTEXT_CHARS` | 24000 | 8000–100000 characters of history plus current input |
| `CHAT_MESSAGE_MAX_CHARS` | 8000 | 1–8000 input characters |
| `CHAT_MAX_OUTPUT_TOKENS` | 1024 | 16–8192 provider generation tokens |
| `CHAT_OUTPUT_MAX_CHARS` | 32000 | 1–64000 decoded output characters |
| `CHAT_RATE_LIMIT` | 20 | Sends, including retries, per user per fixed minute |
| `CHAT_ACTIVE_PER_USER` | 2 | 1–4 active generations across conversations/workers |
| `CHAT_MAX_CONVERSATIONS` | 200 | 1–1000 saved conversations per user |
| `CHAT_MAX_MESSAGES` | 1000 | 2–10000 completed messages per conversation |

Creation is separately limited to 30 requests/user/minute. Turn rows are capped at
twice the configured message limit, including failed request IDs. Rate counters use
the existing shared expiring PostgreSQL table and `make auth-prune` maintenance.
At the turn-record cap, new request IDs are rejected; an existing failed request ID
can still be retried if the completed-message and active-request limits permit it.
Retries reuse the turn row and remain subject to the send rate limit.
Limits apply to each account; they do not replace deployment-wide bot protection.
Context characters are a bounded approximation, not exact tokenizer accounting;
older complete pairs are omitted once either budget is exhausted. The fixed system
instruction is additional. Check model-specific context limits when changing models.

The API rejects unknown body fields, blank/NUL-containing text, invalid UUIDs,
unsupported models, and JSON bodies over 64 KiB (including chunked bodies). Incoming
conversation and provider text remain untrusted. React renders text without HTML
or markdown execution. User content never becomes a system instruction or a tool
call. Prompt injection cannot grant external actions because no such capabilities
exist. Sessions are checked at request start; logout does not revoke already sent
provider data. The authenticated UI cancels requests and clears private views when
it unmounts, logs out, or changes accounts.

nginx disables response buffering and uses a 200-second upstream timeout. The
browser aborts on Stop reply/unmount and has a 195-second hard limit; server
provider calls have their shorter configured deadline. No DB connection is held
while waiting for provider tokens. PostgreSQL statement/pool limits remain in force.

## Deterministic local demonstration and acceptance

For an explicit local demonstration, add these to the ignored `.env` and run
`make up`. Select `mock · deterministic` for a new conversation:

```dotenv
CHAT_ENABLE_MOCK=true
CHAT_DEFAULT_PROVIDER=mock
```

This is a labeled echo-based companion demo, requires no external AI service, and
is prohibited in production. Real provider failures never silently select it.

```sh
make install
make install-chat-browser   # install Playwright Chromium once
make verify                 # all prior gates plus make test-chat
make test-chat              # standalone deterministic browser acceptance
```

`make test-chat` derives the disposable test database URL from Compose, creates a
unique schema, applies all migrations there, launches a separate backend on 8002
and Vite on 5175, and runs Chromium desktop/mobile cases. It checks actual progressive
text, cookie authentication/restoration, stop/retry without duplicate saved messages,
history reopening, rename/delete, logout, browser errors, and viewport overflow.
It drops only its own schema and stops only its own processes in cleanup. It does
not change development provider settings, create development users, or call OpenAI.
Override `CHAT_TEST_API_PORT` and `CHAT_TEST_UI_PORT` if needed. Browser screenshots
and failure traces are ignored under `frontend/test-results`; server logs are ignored
under `.local/validation/chat-*.log`. Chromium must be installed on each host; Linux
CI additionally uses `npx playwright install --with-deps chromium`.
