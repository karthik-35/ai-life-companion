import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { getSystemStatus } from "../src/api.ts";

const live = { status: "ok", service: "ai-life-companion", version: "0.1.0" };
const ready = { status: "ready", database: "connected", schema: "current" };

afterEach(() => mock.restoreAll());

function responses(healthBody = live, readyBody = ready, readyStatus = 200) {
  return mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(options.cache, "no-store");
    assert.ok(options.signal instanceof AbortSignal);
    return new Response(
      JSON.stringify(url.endsWith("/health") ? healthBody : readyBody),
      {
        status: url.endsWith("/health") ? 200 : readyStatus,
        headers: { "Content-Type": "application/json" },
      },
    );
  });
}

test("accepts the health contract and requests both versioned endpoints", async () => {
  const fetch = responses();
  const result = await getSystemStatus(new AbortController().signal);
  assert.deepEqual(
    { ...result, checkedAt: null },
    {
      api: "online",
      database: "connected",
      schema: "current",
      version: "0.1.0",
      checkedAt: null,
    },
  );
  assert.ok(result.checkedAt instanceof Date);
  assert.deepEqual(fetch.mock.calls.map((call) => call.arguments[0]).sort(), [
    "/api/v1/health",
    "/api/v1/ready",
  ]);
});

test("rejects a health payload from an unrelated service", async () => {
  responses({ ...live, service: "another-app" });
  assert.equal(
    (await getSystemStatus(new AbortController().signal)).api,
    "offline",
  );
});

const invalidReadiness = [
  [null, 200],
  [{ status: "ready", database: "unavailable", schema: "current" }, 200],
  [{ status: "not_ready", database: "connected", schema: "current" }, 200],
  [{ status: "ready", database: "connected", schema: "current" }, 503],
  [{ status: "not_ready", database: "connected", schema: "current" }, 503],
  [{ status: "not_ready", database: "connected", schema: "invented" }, 503],
  [ready, 500],
];

for (const [index, [body, code]] of invalidReadiness.entries()) {
  test(`rejects inconsistent readiness case ${index + 1} (HTTP ${code})`, async () => {
    responses(live, body, code);
    const result = await getSystemStatus(new AbortController().signal);
    assert.equal(result.database, "unavailable");
    assert.equal(result.schema, "unknown");
  });
}

test("handles invalid JSON from a proxy without showing an online service", async () => {
  mock.method(
    globalThis,
    "fetch",
    async () => new Response("<html>Error</html>", { status: 502 }),
  );
  assert.equal(
    (await getSystemStatus(new AbortController().signal)).api,
    "offline",
  );
});

test("preserves API liveness when PostgreSQL is unavailable", async () => {
  responses(
    live,
    { status: "not_ready", database: "unavailable", schema: "unknown" },
    503,
  );
  const result = await getSystemStatus(new AbortController().signal);
  assert.equal(result.api, "online");
  assert.equal(result.database, "unavailable");
});

test("preserves the migration-required state", async () => {
  responses(
    live,
    { status: "not_ready", database: "connected", schema: "outdated" },
    503,
  );
  const result = await getSystemStatus(new AbortController().signal);
  assert.equal(result.database, "connected");
  assert.equal(result.schema, "outdated");
});

test("propagates cancellation signals and safely reports failed checks", async () => {
  const controller = new AbortController();
  controller.abort();
  mock.method(globalThis, "fetch", async (_url, options) => {
    assert.equal(options.signal, controller.signal);
    options.signal.throwIfAborted();
  });
  const result = await getSystemStatus(controller.signal);
  assert.equal(result.api, "offline");
  assert.equal(result.database, "unavailable");
});
