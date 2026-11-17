import { AuthError, request } from "./auth-api";

export type Conversation = {
  id: string;
  title: string;
  provider: string;
  model: string;
  created_at: string;
  updated_at: string;
};
export type Message = {
  id: string;
  turn_id: string;
  role: "user" | "assistant";
  content: string;
  provider: string;
  model: string;
  created_at: string;
};
export type History = {
  messages: Message[];
  has_more: boolean;
  next_before: string | null;
};
export type Providers = {
  default_provider: string;
  message_max_chars: number;
  providers: { id: string; models: string[]; configured: boolean }[];
};
export type Done = {
  type: "done";
  request_id: string;
  user_message: Message;
  assistant_message: Message;
};
export type Pending = { request_id: string; content: string };

function invalid(): never {
  throw new AuthError(
    502,
    "invalid_response",
    "The reply was interrupted. Retry your message.",
  );
}
function isMessage(value: unknown): value is Message {
  if (!value || typeof value !== "object") return false;
  const m = value as Message;
  return (
    typeof m.id === "string" &&
    typeof m.turn_id === "string" &&
    typeof m.content === "string" &&
    ["user", "assistant"].includes(m.role)
  );
}

export const chatApi = {
  providers: (signal?: AbortSignal) =>
    request<Providers>("/conversations/providers", "GET", undefined, signal),
  list: (signal?: AbortSignal, offset = 0) =>
    request<Conversation[]>(
      `/conversations?limit=50&offset=${offset}`,
      "GET",
      undefined,
      signal,
    ),
  create: (
    provider: string,
    model: string,
    title: string,
    signal?: AbortSignal,
  ) =>
    request<Conversation>(
      "/conversations",
      "POST",
      { provider, model, title },
      signal,
    ),
  open: (id: string, signal?: AbortSignal) =>
    request<Conversation>(
      `/conversations/${encodeURIComponent(id)}`,
      "GET",
      undefined,
      signal,
    ),
  history: (id: string, signal?: AbortSignal, before?: string) =>
    request<History>(
      `/conversations/${encodeURIComponent(id)}/messages${before ? `?before=${encodeURIComponent(before)}` : ""}`,
      "GET",
      undefined,
      signal,
    ),
  rename: (id: string, title: string) =>
    request<Conversation>(`/conversations/${encodeURIComponent(id)}`, "PATCH", {
      title,
    }),
  remove: (id: string) =>
    request<void>(`/conversations/${encodeURIComponent(id)}`, "DELETE"),
  async send(
    id: string,
    pending: Pending,
    onDelta: (text: string) => void,
    signal: AbortSignal,
  ): Promise<Done> {
    const bounded = AbortSignal.any([signal, AbortSignal.timeout(195000)]);
    const csrf = await request<{ csrf_token: string }>(
      "/auth/csrf",
      "GET",
      undefined,
      bounded,
    );
    if (typeof csrf.csrf_token !== "string") invalid();
    const response = await fetch(
      `/api/v1/conversations/${encodeURIComponent(id)}/messages`,
      {
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
        signal: bounded,
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrf.csrf_token,
        },
        body: JSON.stringify({ ...pending, stream: true }),
      },
    );
    if (!response.ok) {
      let payload;
      try {
        payload = await response.json();
      } catch {
        invalid();
      }
      throw new AuthError(
        response.status,
        payload?.error?.code || "chat_failed",
        payload?.error?.message || "Unable to send your message.",
      );
    }
    if (
      !response.body ||
      !response.headers.get("Content-Type")?.includes("application/x-ndjson")
    )
      invalid();
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let outputLength = 0;
    try {
      while (true) {
        const { done, value } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        if (buffer.length > 1200000) invalid();
        let newline;
        while ((newline = buffer.indexOf("\n")) >= 0) {
          const line = buffer.slice(0, newline);
          buffer = buffer.slice(newline + 1);
          if (!line.trim()) continue;
          let event;
          try {
            event = JSON.parse(line);
          } catch {
            invalid();
          }
          if (event.type === "delta" && typeof event.text === "string") {
            outputLength += event.text.length;
            if (outputLength > 128000) invalid();
            onDelta(event.text);
          } else if (
            event.type === "done" &&
            event.request_id === pending.request_id &&
            isMessage(event.user_message) &&
            isMessage(event.assistant_message)
          ) {
            return event as Done;
          } else if (
            event.type === "error" &&
            typeof event.code === "string" &&
            typeof event.message === "string"
          ) {
            throw new AuthError(503, event.code, event.message);
          } else invalid();
        }
        if (done) invalid();
      }
    } finally {
      await reader.cancel().catch(() => undefined);
      reader.releaseLock();
    }
  },
};
