import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AuthApp from "./AuthApp";
import type { Item, User } from "./auth-api";

const alice = {
  id: "00000000-0000-0000-0000-000000000001",
  email: "alice@example.com",
};
const password = "a frontend test passphrase";

function response(body: unknown, status = 200) {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function service(initial: User | null = null) {
  let current = initial;
  let items: Item[] = [];
  const options = {
    meFailure: false,
    invalidLogin: false,
    limited: false,
    logoutFailure: false,
    itemsExpired: false,
  };
  const fetch = vi.fn(
    async (path: string, init?: RequestInit): Promise<Response> => {
      if (path.startsWith("/api/v1/conversations?")) return response([]);
      if (path === "/api/v1/conversations/providers")
        return response({
          default_provider: "ollama",
          message_max_chars: 8000,
          providers: [{ id: "ollama", models: ["llama3.2"], configured: true }],
        });
      if (path === "/api/v1/auth/me") {
        if (options.meFailure) throw new TypeError("network failure");
        return current
          ? response(current)
          : response({ error: { code: "authentication_required" } }, 401);
      }
      if (path === "/api/v1/auth/csrf")
        return response({ csrf_token: "test-only-csrf" });
      if (path === "/api/v1/auth/login" || path === "/api/v1/auth/register") {
        expect(init?.headers).toMatchObject({
          "X-CSRF-Token": "test-only-csrf",
        });
        if (options.limited)
          return response(
            {
              error: {
                code: "rate_limited",
                message: "Too many attempts. Try again later.",
              },
            },
            429,
          );
        if (options.invalidLogin)
          return response(
            {
              error: {
                code: "invalid_credentials",
                message: "Invalid email or password",
              },
            },
            401,
          );
        current = alice;
        return response(alice, path.endsWith("register") ? 201 : 200);
      }
      if (path === "/api/v1/auth/logout") {
        if (options.logoutFailure) throw new TypeError("offline");
        current = null;
        return response(null, 204);
      }
      if (path === "/api/v1/items" && init?.method === "GET") {
        return options.itemsExpired
          ? response({ error: { code: "authentication_required" } }, 401)
          : response(items);
      }
      if (path === "/api/v1/items" && init?.method === "POST") {
        const { label } = JSON.parse(String(init.body));
        const item = {
          id: "item-1",
          label,
          created_at: "2026-11-12T00:00:00Z",
        };
        items = [...items, item];
        return response(item, 201);
      }
      if (path === "/api/v1/items/item-1" && init?.method === "PATCH") {
        const { label } = JSON.parse(String(init.body));
        items = items.map((item) => ({ ...item, label }));
        return response(items[0]);
      }
      if (path === "/api/v1/items/item-1" && init?.method === "DELETE") {
        items = [];
        return response(null, 204);
      }
      if (path.endsWith("/health"))
        return response({
          status: "ok",
          service: "ai-life-companion",
          version: "0.1.0",
        });
      if (path.endsWith("/ready"))
        return response({
          status: "ready",
          database: "connected",
          schema: "current",
        });
      throw new Error(`Unexpected test request ${path}`);
    },
  );
  vi.stubGlobal("fetch", fetch);
  return {
    fetch,
    options,
    switchAccount(value: User) {
      current = value;
      items = [];
    },
  };
}

beforeEach(() => window.history.replaceState({}, "", "/"));

async function credentials(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Email"), alice.email);
  await user.type(screen.getByLabelText("Password"), password);
}

describe("authenticated application", () => {
  it("protects the workspace and redirects anonymous navigation to login", async () => {
    service();
    render(<AuthApp />);
    expect(screen.getByRole("status")).toHaveTextContent(
      "Restoring your session",
    );
    expect(
      await screen.findByRole("heading", { name: "Welcome back" }),
    ).toBeInTheDocument();
    await waitFor(() => expect(window.location.pathname).toBe("/login"));
    expect(screen.queryByText("Workspace health")).not.toBeInTheDocument();
  });

  it("restores an existing cookie session without storing tokens in browser storage", async () => {
    const api = service(alice);
    const storage = vi.spyOn(Storage.prototype, "setItem");
    render(<AuthApp />);
    expect(await screen.findByText(alice.email)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Sign out" }),
    ).toBeInTheDocument();
    expect(api.fetch).toHaveBeenCalledWith(
      "/api/v1/auth/me",
      expect.objectContaining({
        credentials: "same-origin",
        cache: "no-store",
      }),
    );
    expect(storage).not.toHaveBeenCalled();
  });

  it("signs in using a CSRF header and reveals the protected workspace", async () => {
    const api = service();
    const user = userEvent.setup();
    render(<AuthApp />);
    await screen.findByRole("heading", { name: "Welcome back" });
    await credentials(user);
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText(alice.email)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Workspace" }));
    expect(
      screen.getByRole("heading", { name: "Private workspace items" }),
    ).toBeInTheDocument();
    const call = api.fetch.mock.calls.find(([path]) =>
      path.endsWith("/auth/login"),
    );
    expect(call?.[1]?.credentials).toBe("same-origin");
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({
      email: alice.email,
      password,
    });
  });

  it("navigates to registration and creates an account", async () => {
    const api = service();
    const user = userEvent.setup();
    render(<AuthApp />);
    await user.click(
      await screen.findByRole("link", { name: "Create an account" }),
    );
    expect(window.location.pathname).toBe("/register");
    expect(
      screen.getByRole("heading", { name: "Create your account" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toHaveAttribute(
      "autocomplete",
      "new-password",
    );
    await credentials(user);
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText(alice.email)).toBeInTheDocument();
    expect(
      api.fetch.mock.calls.some(([path]) => path.endsWith("/auth/register")),
    ).toBe(true);
    expect(window.location.pathname).toBe("/");
  });

  it("shows sanitized credential errors and clears the password field", async () => {
    const api = service();
    api.options.invalidLogin = true;
    const user = userEvent.setup();
    render(<AuthApp />);
    await screen.findByRole("heading", { name: "Welcome back" });
    await credentials(user);
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Invalid email or password",
    );
    expect(screen.getByLabelText("Password")).toHaveValue("");
    expect(screen.queryByText("Workspace health")).not.toBeInTheDocument();
  });

  it("shows a rate-limit error while keeping the login form usable", async () => {
    const api = service();
    api.options.limited = true;
    const user = userEvent.setup();
    render(<AuthApp />);
    await screen.findByRole("heading", { name: "Welcome back" });
    await credentials(user);
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Too many attempts",
    );
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
  });

  it("allows retrying a failed session restoration", async () => {
    const api = service(alice);
    api.options.meFailure = true;
    const user = userEvent.setup();
    render(<AuthApp />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Unable to restore your session",
    );
    api.options.meFailure = false;
    await user.click(screen.getByRole("button", { name: "Retry session" }));
    expect(await screen.findByText(alice.email)).toBeInTheDocument();
  });

  it("signs out and removes private content from the application", async () => {
    service(alice);
    const user = userEvent.setup();
    render(<AuthApp />);
    await user.click(await screen.findByRole("button", { name: "Sign out" }));
    expect(
      await screen.findByRole("heading", { name: "Welcome back" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(alice.email)).not.toBeInTheDocument();
    expect(
      screen.queryByText("Private workspace items"),
    ).not.toBeInTheDocument();
  });

  it("does not claim successful logout after a network error", async () => {
    const api = service(alice);
    api.options.logoutFailure = true;
    const user = userEvent.setup();
    render(<AuthApp />);
    await user.click(await screen.findByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Sign out could not be confirmed",
    );
    expect(screen.getByText(alice.email)).toBeInTheDocument();
  });

  it("returns to login when a protected request reports an expired session", async () => {
    const api = service(alice);
    api.options.itemsExpired = true;
    render(<AuthApp />);
    await userEvent
      .setup()
      .click(await screen.findByRole("button", { name: "Workspace" }));
    expect(
      await screen.findByRole("heading", { name: "Welcome back" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(alice.email)).not.toBeInTheDocument();
  });

  it("creates, renames, and deletes the private example resource", async () => {
    service(alice);
    const user = userEvent.setup();
    render(<AuthApp />);
    await user.click(await screen.findByRole("button", { name: "Workspace" }));
    await screen.findByRole("heading", { name: "Private workspace items" });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Add item" })).toBeEnabled(),
    );
    await user.type(screen.getByLabelText("New item"), "My workspace label");
    await user.click(screen.getByRole("button", { name: "Add item" }));
    await user.click(
      await screen.findByRole("button", { name: "Rename My workspace label" }),
    );
    await user.clear(screen.getByLabelText("Rename item"));
    await user.type(screen.getByLabelText("Rename item"), "Renamed label");
    await user.click(screen.getByRole("button", { name: "Save label" }));
    await user.click(
      await screen.findByRole("button", { name: "Delete Renamed label" }),
    );
    await waitFor(() =>
      expect(screen.queryByText("Renamed label")).not.toBeInTheDocument(),
    );
  });

  it("revalidates on focus and clears the previous account's private view", async () => {
    const api = service(alice);
    const user = userEvent.setup();
    render(<AuthApp />);
    await user.click(await screen.findByRole("button", { name: "Workspace" }));
    await screen.findByRole("heading", { name: "Private workspace items" });
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Add item" })).toBeEnabled(),
    );
    await user.type(screen.getByLabelText("New item"), "Alice private label");
    await user.click(screen.getByRole("button", { name: "Add item" }));
    await screen.findByText("Alice private label");
    api.switchAccount({
      id: "00000000-0000-0000-0000-000000000002",
      email: "bob@example.com",
    });
    act(() => window.dispatchEvent(new Event("focus")));
    expect(screen.queryByText("Alice private label")).not.toBeInTheDocument();
    expect(await screen.findByText("bob@example.com")).toBeInTheDocument();
    expect(screen.queryByText(alice.email)).not.toBeInTheDocument();
  });
});
