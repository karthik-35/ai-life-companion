import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { AuthError, authApi } from "./auth-api";
import type { Item } from "./auth-api";

export default function PrivateItems({ onExpired }: { onExpired: () => void }) {
  const [items, setItems] = useState<Item[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [label, setLabel] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    void authApi
      .listItems()
      .then((value) => {
        if (active) setItems(value);
      })
      .catch((cause: unknown) => {
        if (!active) return;
        if (cause instanceof AuthError && cause.status === 401) onExpired();
        else setError("Unable to load your private items.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [onExpired]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = editing
        ? await authApi.updateItem(editing, label)
        : await authApi.createItem(label);
      setItems((current) =>
        editing
          ? current.map((item) => (item.id === editing ? result : item))
          : [...current, result],
      );
      setLabel("");
      setEditing(null);
    } catch (cause) {
      if (cause instanceof AuthError && cause.status === 401) onExpired();
      else setError("Unable to save your item. Please try again.");
    } finally {
      setBusy(false);
    }
  }
  async function remove(id: string) {
    setBusy(true);
    setError("");
    try {
      await authApi.deleteItem(id);
      setItems((current) => current.filter((item) => item.id !== id));
    } catch (cause) {
      if (cause instanceof AuthError && cause.status === 401) onExpired();
      else setError("Unable to delete your item. Please try again.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="private-items" aria-labelledby="private-items-title">
      <p className="eyebrow">JUST FOR YOU</p>
      <h2 id="private-items-title">Private workspace items</h2>
      <p className="intro-copy">
        Small labels for your workspace, available only to your account.
      </p>
      {loading ? (
        <p role="status">Loading your items…</p>
      ) : (
        <ul>
          {items.map((item) => (
            <li key={item.id}>
              <span>{item.label}</span>
              <button
                disabled={busy}
                onClick={() => {
                  setEditing(item.id);
                  setLabel(item.label);
                }}
                aria-label={`Rename ${item.label}`}
              >
                Rename
              </button>
              <button
                disabled={busy}
                onClick={() => void remove(item.id)}
                aria-label={`Delete ${item.label}`}
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
      {error && <p role="alert">{error}</p>}
      <form onSubmit={(event) => void submit(event)}>
        <label htmlFor="item-label">
          {editing ? "Rename item" : "New item"}
        </label>
        <input
          id="item-label"
          value={label}
          onChange={(event) => setLabel(event.target.value)}
          required
          minLength={1}
          maxLength={120}
          disabled={busy || loading}
        />
        <button disabled={busy || loading}>
          {busy ? "Saving…" : editing ? "Save label" : "Add item"}
        </button>
        {editing && (
          <button
            type="button"
            onClick={() => {
              setEditing(null);
              setLabel("");
            }}
          >
            Cancel
          </button>
        )}
      </form>
    </section>
  );
}
