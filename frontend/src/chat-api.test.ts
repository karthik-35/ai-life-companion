import { describe, expect, it, vi } from "vitest";
import { chatApi } from "./chat-api";
import { AuthError } from "./auth-api";

const pending = { request_id: "retry-id", content: "private question" };
const message = {
  id: "m1",
  turn_id: "t1",
  role: "user",
  content: "private question",
};
const done = {
  type: "done",
  request_id: pending.request_id,
  user_message: message,
  assistant_message: {
    ...message,
    id: "m2",
    role: "assistant",
    content: "hello 🌿",
  },
};
function stream(chunks: string[]) {
  return new Response(
    new ReadableStream({
      start(controller) {
        chunks.forEach((chunk) =>
          controller.enqueue(new TextEncoder().encode(chunk)),
        );
        controller.close();
      },
    }),
    { headers: { "Content-Type": "application/x-ndjson" } },
  );
}
function mock(response: Response) {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(
      new Response(JSON.stringify({ csrf_token: "csrf-test" })),
    )
    .mockResolvedValueOnce(response);
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

describe("streaming chat client", () => {
  it("reads fragmented frames progressively, uses CSRF and preserves retry identity", async () => {
    const wire =
      JSON.stringify({ type: "delta", text: "hello 🌿" }) +
      "\n" +
      JSON.stringify(done) +
      "\n";
    const fetch = mock(
      stream([wire.slice(0, 8), wire.slice(8, 40), wire.slice(40)]),
    );
    const delta = vi.fn();
    expect(
      await chatApi.send(
        "conversation",
        pending,
        delta,
        new AbortController().signal,
      ),
    ).toEqual(done);
    expect(delta).toHaveBeenCalledExactlyOnceWith("hello 🌿");
    expect(fetch.mock.calls[1][1]).toMatchObject({
      credentials: "same-origin",
      cache: "no-store",
      headers: { "X-CSRF-Token": "csrf-test" },
    });
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({
      ...pending,
      stream: true,
    });
  });

  it.each([
    "invalid\n",
    '{"type":"delta","text":"partial"}\n',
    JSON.stringify({ ...done, request_id: "wrong" }) + "\n",
    '{"type":"done"}\n',
  ])("rejects malformed, truncated or mismatched streams", async (wire) => {
    mock(stream([wire]));
    await expect(
      chatApi.send("c", pending, vi.fn(), new AbortController().signal),
    ).rejects.toBeInstanceOf(AuthError);
  });

  it("accepts a fully escaped Unicode response at the server's maximum output size", async () => {
    const large = { ...done, assistant_message: { ...done.assistant_message, content: "🌿".repeat(64000) } };
    const wire = JSON.stringify(large).replace(/🌿/gu, "\\ud83c\\udf3f") + "\n";
    mock(stream([wire]));
    const result = await chatApi.send("c", pending, vi.fn(), new AbortController().signal);
    expect(result.assistant_message.content).toHaveLength(128000);
  });

  it("surfaces sanitized in-band provider failures", async () => {
    mock(
      stream([
        JSON.stringify({
          type: "error",
          code: "provider_timeout",
          message: "The provider timed out",
        }) + "\n",
      ]),
    );
    await expect(
      chatApi.send("c", pending, vi.fn(), new AbortController().signal),
    ).rejects.toMatchObject({ code: "provider_timeout" });
  });

  it("reports session expiry before reading a stream", async () => {
    mock(
      new Response(
        JSON.stringify({
          error: { code: "authentication_required", message: "Sign in" },
        }),
        { status: 401 },
      ),
    );
    await expect(
      chatApi.send("c", pending, vi.fn(), new AbortController().signal),
    ).rejects.toMatchObject({ status: 401 });
  });

  it("propagates a cancellation signal to the streaming request", async () => {
    const controller = new AbortController();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (path, init) => {
        if (path.endsWith("/csrf"))
          return new Response(JSON.stringify({ csrf_token: "csrf-test" }));
        return new Promise((_resolve, reject) =>
          init.signal.addEventListener("abort", () =>
            reject(new DOMException("Aborted", "AbortError")),
          ),
        );
      }),
    );
    const result = chatApi.send("c", pending, vi.fn(), controller.signal);
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    controller.abort();
    await expect(result).rejects.toMatchObject({ name: "AbortError" });
  });
});
