import { vi } from "vitest";

export const live = {
  status: "ok",
  service: "ai-life-companion",
  version: "0.1.0",
};
export const ready = {
  status: "ready",
  database: "connected",
  schema: "current",
};

export function mockResponses(
  healthBody: unknown = live,
  readyBody: unknown = ready,
  readyStatus = 200,
) {
  const mock = vi.fn(
    async (url: string) =>
      new Response(
        JSON.stringify(url.endsWith("/health") ? healthBody : readyBody),
        {
          status: url.endsWith("/health") ? 200 : readyStatus,
          headers: { "Content-Type": "application/json" },
        },
      ),
  );
  vi.stubGlobal("fetch", mock);
  return mock;
}
