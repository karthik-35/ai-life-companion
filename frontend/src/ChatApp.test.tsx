import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import ChatApp from "./ChatApp";
import { chatApi } from "./chat-api";
import { AuthError } from "./auth-api";

const conversation = {
  id: "c1",
  title: "An evening thought",
  provider: "ollama",
  model: "llama3.2",
  created_at: "2026-11-17",
  updated_at: "2026-11-17",
};
const userMessage = {
  id: "m1",
  turn_id: "t1",
  role: "user" as const,
  content: "hello",
  provider: "ollama",
  model: "llama3.2",
  created_at: "2026-11-17",
};
const assistantMessage = {
  ...userMessage,
  id: "m2",
  role: "assistant" as const,
  content: "A thoughtful reply",
};
function setup(saved = false) {
  vi.spyOn(chatApi, "list").mockResolvedValue(saved ? [conversation] : []);
  vi.spyOn(chatApi, "providers").mockResolvedValue({
    default_provider: "ollama",
    message_max_chars: 8000,
    providers: [
      { id: "ollama", models: ["llama3.2"], configured: true },
      { id: "openai", models: ["test-model"], configured: false },
    ],
  });
  vi.spyOn(chatApi, "create").mockResolvedValue(conversation);
  vi.spyOn(chatApi, "open").mockResolvedValue(conversation);
  vi.spyOn(chatApi, "history").mockResolvedValue({
    messages: [userMessage, assistantMessage],
    has_more: false,
    next_before: null,
  });
  vi.spyOn(chatApi, "rename").mockImplementation(async (_id, title) => ({
    ...conversation,
    title,
  }));
  vi.spyOn(chatApi, "remove").mockResolvedValue();
  const send = vi
    .spyOn(chatApi, "send")
    .mockImplementation(async (_id, pending, onDelta) => {
      onDelta("A thoughtful reply");
      return {
        type: "done",
        request_id: pending.request_id,
        user_message: { ...userMessage, content: pending.content },
        assistant_message: assistantMessage,
      };
    });
  const expired = vi.fn();
  const result = render(
    <ChatApp
      account={<button>Sign out</button>}
      workspace={<p>Existing workspace</p>}
      onExpired={expired}
    />,
  );
  return { ...result, send, expired, user: userEvent.setup() };
}

describe("companion chat", () => {
  it("creates a conversation, sends a message and displays saved responses", async () => {
    const { user } = setup();
    const input = await screen.findByLabelText("Message your companion");
    await waitFor(() => expect(input).toBeEnabled());
    await user.type(input, "Help me reflect");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("A thoughtful reply")).toBeInTheDocument();
    expect(screen.getByText("Help me reflect")).toBeInTheDocument();
    expect(chatApi.create).toHaveBeenCalledWith(
      "ollama",
      "llama3.2",
      "Help me reflect",
      expect.any(AbortSignal),
    );
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("keeps Unicode characters intact when deriving a conversation title", async () => {
    const { user } = setup();
    await waitFor(() => expect(screen.getByLabelText("Message your companion")).toBeEnabled());
    await user.type(screen.getByLabelText("Message your companion"), "a".repeat(119) + "🌿 extra");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await screen.findByText("A thoughtful reply");
    expect(chatApi.create).toHaveBeenCalledWith("ollama", "llama3.2", "a".repeat(119) + "🌿", expect.any(AbortSignal));
  });

  it("renders progressive output before the reply completes", async () => {
    const { user, send } = setup();
    let finish: (
      value: Awaited<ReturnType<typeof chatApi.send>>,
    ) => void = () => undefined;
    send.mockImplementation(async (_id, pending, delta) => {
      delta("First words");
      return new Promise((resolve) => {
        finish = (value) =>
          resolve({ ...value, request_id: pending.request_id });
      });
    });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Send" })).toBeDisabled(),
    );
    await user.type(screen.getByLabelText("Message your companion"), "hello");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("First words")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Stop reply" })).toBeEnabled();
    await act(async () =>
      finish({
        type: "done",
        request_id: "",
        user_message: userMessage,
        assistant_message: assistantMessage,
      }),
    );
    expect(await screen.findByText("A thoughtful reply")).toBeInTheDocument();
  });

  it("opens previous history and starts a fresh chat", async () => {
    const { user } = setup(true);
    await user.click(
      await screen.findByRole("button", { name: "Open An evening thought" }),
    );
    expect(await screen.findByText("A thoughtful reply")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "＋ New Chat" }));
    expect(screen.queryByText("A thoughtful reply")).not.toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "What’s on your mind?" }),
    ).toBeInTheDocument();
  });

  it("renames and confirms deletion of a conversation", async () => {
    const { user } = setup(true);
    await user.click(
      await screen.findByRole("button", { name: "Rename An evening thought" }),
    );
    await user.clear(screen.getByLabelText("Conversation title"));
    await user.type(
      screen.getByLabelText("Conversation title"),
      "Fresh perspective",
    );
    await user.click(screen.getByRole("button", { name: "Save title" }));
    await user.click(
      await screen.findByRole("button", { name: "Delete Fresh perspective" }),
    );
    expect(chatApi.remove).not.toHaveBeenCalled();
    await user.click(
      screen.getByRole("button", { name: "Delete conversation" }),
    );
    await waitFor(() =>
      expect(screen.queryByText("Fresh perspective")).not.toBeInTheDocument(),
    );
    expect(chatApi.remove).toHaveBeenCalledWith("c1");
  });

  it("retries a failed reply with the same request ID and text", async () => {
    const { user, send } = setup();
    send.mockRejectedValueOnce(
      new AuthError(503, "provider_unavailable", "Provider is offline"),
    );
    await waitFor(() =>
      expect(screen.getByLabelText("Message your companion")).toBeEnabled(),
    );
    await user.type(screen.getByLabelText("Message your companion"), "hello");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Provider is offline",
    );
    await user.click(screen.getByRole("button", { name: "Retry message" }));
    await screen.findByText("A thoughtful reply");
    expect(send.mock.calls[0][1]).toEqual(send.mock.calls[1][1]);
    expect(screen.getAllByText("hello")).toHaveLength(1);
  });

  it("stops a stream and aborts work when unmounted", async () => {
    const { user, send, unmount } = setup();
    let signal: AbortSignal | undefined;
    send.mockImplementation(async (_id, _pending, delta, inputSignal) => {
      signal = inputSignal;
      delta("Partial reply");
      return new Promise((_resolve, reject) =>
        inputSignal.addEventListener("abort", () =>
          reject(new DOMException("Aborted", "AbortError")),
        ),
      );
    });
    await waitFor(() =>
      expect(screen.getByLabelText("Message your companion")).toBeEnabled(),
    );
    await user.type(screen.getByLabelText("Message your companion"), "hello");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await user.click(await screen.findByRole("button", { name: "Stop reply" }));
    expect(signal?.aborted).toBe(true);
    expect(await screen.findByRole("alert")).toHaveTextContent("Reply stopped");
    await user.click(screen.getByRole("button", { name: "Retry message" }));
    unmount();
    expect(signal?.aborted).toBe(true);
  });

  it("clears private views through the session expiry callback", async () => {
    const { user, expired } = setup(true);
    vi.mocked(chatApi.open).mockRejectedValueOnce(
      new AuthError(401, "authentication_required", "Sign in"),
    );
    await user.click(
      await screen.findByRole("button", { name: "Open An evening thought" }),
    );
    await waitFor(() => expect(expired).toHaveBeenCalled());
  });

  it("renders hostile message text without interpreting HTML", async () => {
    const { user } = setup(true);
    vi.mocked(chatApi.history).mockResolvedValueOnce({
      messages: [
        { ...assistantMessage, content: '<img src=x onerror="alert(1)">' },
      ],
      has_more: false,
      next_before: null,
    });
    await user.click(
      await screen.findByRole("button", { name: "Open An evening thought" }),
    );
    expect(
      await screen.findByText('<img src=x onerror="alert(1)">'),
    ).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("keeps the existing workspace accessible", async () => {
    const { user } = setup();
    await user.click(screen.getByRole("button", { name: "Workspace" }));
    expect(screen.getByText("Existing workspace")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Back to chat" }));
    expect(screen.getByRole("main", { name: "Chat" })).toBeInTheDocument();
  });
});
