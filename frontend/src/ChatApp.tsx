import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { AuthError } from "./auth-api";
import { chatApi } from "./chat-api";
import type {
  Conversation,
  History,
  Message,
  Pending,
  Providers,
} from "./chat-api";
import "./chat.css";

export default function ChatApp({
  account,
  workspace,
  onExpired,
}: {
  account: ReactNode;
  workspace: ReactNode;
  onExpired: () => void;
}) {
  const [view, setView] = useState("chat");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [config, setConfig] = useState<Providers | null>(null);
  const [selection, setSelection] = useState("");
  const [current, setCurrent] = useState<Conversation | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [history, setHistory] = useState<History | null>(null);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<Pending | null>(null);
  const [partial, setPartial] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [rename, setRename] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [deleting, setDeleting] = useState<string | null>(null);
  const active = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const bottom = useRef<HTMLDivElement>(null);
  const mounted = useRef(true);

  const failed = useCallback(
    (cause: unknown) => {
      if (cause instanceof AuthError && cause.status === 401) onExpired();
      else
        setError(
          cause instanceof AuthError
            ? cause.message
            : "Unable to reach your companion. Please try again.",
        );
    },
    [onExpired],
  );

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      active.current?.abort();
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let live = true;
    void Promise.all([
      chatApi.list(controller.signal),
      chatApi.providers(controller.signal),
    ])
      .then(([items, providers]) => {
        if (!live) return;
        setConversations(items);
        setHasMore(items.length === 50);
        setConfig(providers);
        const provider =
          providers.providers.find(
            (p) => p.id === providers.default_provider,
          ) || providers.providers[0];
        if (provider) setSelection(`${provider.id}|${provider.models[0]}`);
      })
      .catch((cause) => {
        if (live) failed(cause);
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
      controller.abort();
    };
  }, [failed, reload]);

  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: "end", behavior: "auto" });
  }, [messages, partial]);

  function reset() {
    generation.current++;
    active.current?.abort();
    setCurrent(null);
    setMessages([]);
    setHistory(null);
    setPending(null);
    setPartial("");
    setDraft("");
    setError("");
    setBusy(false);
    setView("chat");
  }

  async function open(conversation: Conversation) {
    reset();
    const token = generation.current;
    const controller = new AbortController();
    active.current = controller;
    setLoading(true);
    try {
      const [item, value] = await Promise.all([
        chatApi.open(conversation.id, controller.signal),
        chatApi.history(conversation.id, controller.signal),
      ]);
      if (token !== generation.current || !mounted.current) return;
      setCurrent(item);
      setMessages(value.messages);
      setHistory(value);
    } catch (cause) {
      if (token === generation.current && mounted.current) failed(cause);
    } finally {
      if (token === generation.current && mounted.current) setLoading(false);
    }
  }

  async function send(value: Pending) {
    if (busy) return;
    const token = generation.current;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setError("");
    setPartial("");
    setPending(value);
    setDraft("");
    let conversation = current;
    try {
      if (!conversation) {
        const [provider, model] = selection.split("|");
        conversation = await chatApi.create(
          provider,
          model,
          Array.from(value.content.trim()).slice(0, 120).join(""),
          controller.signal,
        );
        if (token !== generation.current || !mounted.current) return;
        setCurrent(conversation);
        setConversations((items) => [conversation!, ...items]);
      }
      const done = await chatApi.send(
        conversation.id,
        value,
        (text) => {
          if (token === generation.current && mounted.current)
            setPartial((previous) => previous + text);
        },
        controller.signal,
      );
      if (token !== generation.current || !mounted.current) return;
      setMessages((previous) => [
        ...previous.filter((m) => m.turn_id !== done.user_message.turn_id),
        done.user_message,
        done.assistant_message,
      ]);
      setPending(null);
      setPartial("");
      const id = conversation.id;
      setConversations((items) => {
        const item = items.find((c) => c.id === id);
        return item
          ? [
              { ...item, updated_at: new Date().toISOString() },
              ...items.filter((c) => c.id !== id),
            ]
          : items;
      });
    } catch (cause) {
      if (token === generation.current && mounted.current) {
        if (controller.signal.aborted)
          setError("Reply stopped. Retry this message to continue.");
        else failed(cause);
      }
    } finally {
      if (token === generation.current && mounted.current) setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!draft.trim() || pending) return;
    void send({ request_id: crypto.randomUUID(), content: draft });
  }

  async function earlier() {
    if (!current || !history?.next_before) return;
    const token = generation.current;
    setLoading(true);
    try {
      const value = await chatApi.history(
        current.id,
        undefined,
        history.next_before,
      );
      if (token === generation.current && mounted.current) {
        setMessages((items) => [...value.messages, ...items]);
        setHistory(value);
      }
    } catch (cause) {
      if (token === generation.current && mounted.current) failed(cause);
    } finally {
      if (token === generation.current && mounted.current) setLoading(false);
    }
  }

  async function saveTitle(event: FormEvent) {
    event.preventDefault();
    if (!rename) return;
    try {
      const item = await chatApi.rename(rename, title);
      if (!mounted.current) return;
      setConversations((items) =>
        items.map((c) => (c.id === item.id ? item : c)),
      );
      setCurrent((c) => (c?.id === item.id ? item : c));
      setRename(null);
    } catch (cause) {
      if (mounted.current) failed(cause);
    }
  }

  async function remove() {
    if (!deleting) return;
    const id = deleting;
    try {
      await chatApi.remove(id);
      if (!mounted.current) return;
      if (current?.id === id) reset();
      setConversations((items) => items.filter((c) => c.id !== id));
      setDeleting(null);
    } catch (cause) {
      if (mounted.current) failed(cause);
    }
  }

  return (
    <div className="companion-shell">
      <aside className="chat-sidebar" aria-label="Conversation history">
        <a
          className="companion-brand"
          href="/"
          onClick={(e) => {
            e.preventDefault();
            reset();
          }}
        >
          <span>
            alc<span className="brand-dot">.</span>
          </span>
          <small>AI LIFE COMPANION</small>
        </a>
        <button className="new-chat" onClick={reset} disabled={loading}>
          ＋ New Chat
        </button>
        <p className="history-label">YOUR CONVERSATIONS</p>
        <nav className="conversation-list" aria-label="Saved conversations">
          {conversations.map((c) => (
            <div
              className={`conversation-row ${current?.id === c.id ? "selected" : ""}`}
              key={c.id}
            >
              <button
                className="conversation-open"
                aria-label={`Open ${c.title}`}
                onClick={() => void open(c)}
                disabled={loading}
                aria-current={current?.id === c.id ? "page" : undefined}
              >
                <span>◌</span>
                <span>{c.title}</span>
              </button>
              <button
                className="conversation-action"
                aria-label={`Rename ${c.title}`}
                onClick={() => {
                  setRename(c.id);
                  setTitle(c.title);
                }}
              >
                ✎
              </button>
              <button
                className="conversation-action"
                aria-label={`Delete ${c.title}`}
                onClick={() => setDeleting(c.id)}
              >
                ×
              </button>
            </div>
          ))}
          {!loading && !conversations.length && (
            <p className="empty-history">
              A fresh start.
              <br />
              Your conversations will appear here.
            </p>
          )}
          {hasMore && (
            <button
              className="quiet-button"
              onClick={() =>
                void chatApi
                  .list(undefined, conversations.length)
                  .then((items) => {
                    setConversations((previous) => [...previous, ...items]);
                    setHasMore(items.length === 50);
                  })
                  .catch(failed)
              }
            >
              More conversations
            </button>
          )}
        </nav>
        <div className="sidebar-note">
          <span aria-hidden="true">✳</span>
          <p>
            A little space
            <br />
            to think out loud.
          </p>
          <small>ONE CONVERSATION AT A TIME</small>
        </div>
        <button
          className="workspace-link"
          onClick={() => {
            active.current?.abort();
            setView(view === "chat" ? "workspace" : "chat");
          }}
        >
          {view === "chat" ? "Workspace" : "Back to chat"}
        </button>
      </aside>
      <div className="chat-body">
        <header className="chat-topbar">
          <span>
            {view === "chat" ? "Your companion" : "Your workspace"}
            <small> A SPACE FOR YOU</small>
          </span>
          {account}
        </header>
        {view === "workspace" ? (
          workspace
        ) : (
          <main className="chat-main" aria-label="Chat">
            <div className="chat-heading">
              <div>
                <p className="eyebrow">LET’S MAKE ROOM FOR WHAT MATTERS</p>
                <h1>{current?.title || "A moment for you."}</h1>
              </div>
              {current && (
                <span className="model-badge">
                  {current.provider} · {current.model}
                </span>
              )}
            </div>
            <div
              className="message-area"
              role="log"
              aria-label="Messages"
              aria-live="polite"
              aria-busy={busy}
            >
              {loading && <p role="status">Loading your conversations…</p>}
              {history?.has_more && (
                <button
                  className="quiet-button"
                  disabled={loading}
                  onClick={() => void earlier()}
                >
                  Load earlier messages
                </button>
              )}
              {!loading && !messages.length && !pending && (
                <div className="chat-welcome">
                  <div className="companion-orbit" aria-hidden="true">
                    ✳
                  </div>
                  <h2>What’s on your mind?</h2>
                  <p>
                    Bring your big questions, small wins,
                    <br />
                    or a thought that needs a little untangling.
                  </p>
                  <div className="starter-prompts">
                    {[
                      "Help me think through my day",
                      "I could use a fresh perspective",
                      "Let’s celebrate a small win",
                    ].map((text) => (
                      <button key={text} onClick={() => setDraft(text)}>
                        {text} <span>↗</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
              {messages.map((m) => (
                <article key={m.id} className={`chat-message ${m.role}`}>
                  <span className="message-avatar" aria-hidden="true">
                    {m.role === "user" ? "Y" : "✳"}
                  </span>
                  <div>
                    <h3>{m.role === "user" ? "You" : "ALC"}</h3>
                    <p>{m.content}</p>
                  </div>
                </article>
              ))}
              {pending && (
                <>
                  <article className="chat-message user">
                    <span className="message-avatar" aria-hidden="true">
                      Y
                    </span>
                    <div>
                      <h3>You</h3>
                      <p>{pending.content}</p>
                    </div>
                  </article>
                  <article className="chat-message assistant">
                    <span className="message-avatar" aria-hidden="true">
                      ✳
                    </span>
                    <div>
                      <h3>ALC {busy && <small>is thinking with you</small>}</h3>
                      <p>
                        {partial ||
                          (busy ? "Taking a moment…" : "Reply incomplete")}
                      </p>
                      {!busy && (
                        <small>Not yet saved as a completed reply.</small>
                      )}
                    </div>
                  </article>
                </>
              )}
              <div ref={bottom} />
            </div>
            <div className="composer-wrap">
              {error && (
                <div className="chat-error" role="alert">
                  <span>{error}</span>
                  {!config && (
                    <button
                      onClick={() => {
                        setError("");
                        setLoading(true);
                        setReload((n) => n + 1);
                      }}
                    >
                      Retry connection
                    </button>
                  )}
                </div>
              )}
              {pending && !busy && (
                <div className="retry-actions">
                  <button onClick={() => void send(pending)}>
                    Retry message
                  </button>
                  <button
                    disabled={!current}
                    onClick={() => {
                      if (current) void open(current);
                    }}
                  >
                    Check saved chat
                  </button>
                </div>
              )}
              <form className="chat-composer" onSubmit={submit}>
                <label className="sr-only" htmlFor="chat-input">
                  Message your companion
                </label>
                <textarea
                  id="chat-input"
                  placeholder="Share what’s on your mind…"
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  maxLength={config?.message_max_chars || 8000}
                  disabled={busy || !!pending || loading}
                  rows={2}
                  onKeyDown={(e) => {
                    if (
                      e.key === "Enter" &&
                      !e.shiftKey &&
                      !e.nativeEvent.isComposing
                    ) {
                      e.preventDefault();
                      e.currentTarget.form?.requestSubmit();
                    }
                  }}
                />
                <div className="composer-controls">
                  {!current ? (
                    <>
                      <label className="sr-only" htmlFor="chat-model">
                        AI provider and model
                      </label>
                      <select
                        id="chat-model"
                        value={selection}
                        onChange={(e) => setSelection(e.target.value)}
                        disabled={busy || loading}
                      >
                        {config?.providers.flatMap((p) =>
                          p.models.map((model) => (
                            <option
                              key={`${p.id}|${model}`}
                              value={`${p.id}|${model}`}
                              disabled={!p.configured}
                            >
                              {p.id} · {model}
                              {!p.configured ? " (not configured)" : ""}
                            </option>
                          )),
                        )}
                      </select>
                    </>
                  ) : (
                    <small>
                      {draft.length} / {config?.message_max_chars || 8000}
                    </small>
                  )}
                  {busy ? (
                    <button
                      type="button"
                      className="send-button"
                      onClick={() => active.current?.abort()}
                    >
                      Stop reply
                    </button>
                  ) : (
                    <button
                      className="send-button"
                      disabled={
                        !draft.trim() || !!pending || loading || !selection
                      }
                    >
                      Send <span aria-hidden="true">↑</span>
                    </button>
                  )}
                </div>
              </form>
              <p className="chat-footnote">
                A thoughtful companion, with an AI’s limitations. You choose
                what to share.
                <br />
                <span>
                  {(current?.provider || selection.split("|")[0]) === "openai"
                    ? "Messages in context are sent to OpenAI."
                    : (current?.provider || selection.split("|")[0]) === "mock"
                      ? "Local demonstration · deterministic replies"
                      : "Messages in context are sent to your configured Ollama server."}
                </span>
              </p>
            </div>
          </main>
        )}
      </div>
      {rename && (
        <div className="modal-backdrop">
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="rename-title"
            className="chat-modal"
          >
            <h2 id="rename-title">Rename conversation</h2>
            <form onSubmit={saveTitle}>
              <label htmlFor="conversation-title">Conversation title</label>
              <input
                autoFocus
                id="conversation-title"
                maxLength={120}
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
              <div>
                <button type="button" onClick={() => setRename(null)}>
                  Cancel
                </button>
                <button disabled={!title.trim()}>Save title</button>
              </div>
            </form>
          </section>
        </div>
      )}
      {deleting && (
        <div className="modal-backdrop">
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-title"
            className="chat-modal"
          >
            <h2 id="delete-title">Delete this conversation?</h2>
            <p>This permanently removes its messages from your workspace.</p>
            <div>
              <button onClick={() => setDeleting(null)}>
                Keep conversation
              </button>
              <button onClick={() => void remove()}>Delete conversation</button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
