export type User = { id: string; email: string };
export type Item = { id: string; label: string; created_at: string };

export class AuthError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

export async function request<T>(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (method !== "GET") {
    const csrf = await request<{ csrf_token: string }>(
      "/auth/csrf",
      "GET",
      undefined,
      signal,
    );
    if (typeof csrf.csrf_token !== "string")
      throw new AuthError(
        502,
        "invalid_response",
        "Unable to verify this request.",
      );
    headers["X-CSRF-Token"] = csrf.csrf_token;
  }
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers,
      credentials: "same-origin",
      cache: "no-store",
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: signal
        ? AbortSignal.any([signal, AbortSignal.timeout(8000)])
        : AbortSignal.timeout(8000),
    });
  } catch {
    throw new AuthError(
      0,
      "network_error",
      "Unable to reach your workspace. Please try again.",
    );
  }
  if (response.status === 204) return undefined as T;
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new AuthError(
      502,
      "invalid_response",
      "The service returned an unexpected response.",
    );
  }
  if (!response.ok) {
    throw new AuthError(
      response.status,
      typeof payload?.error?.code === "string"
        ? payload.error.code
        : "request_failed",
      typeof payload?.error?.message === "string"
        ? payload.error.message
        : "Unable to complete this request.",
    );
  }
  return payload as T;
}

function user(value: User): User {
  if (
    !value ||
    typeof value.id !== "string" ||
    typeof value.email !== "string"
  ) {
    throw new AuthError(
      502,
      "invalid_response",
      "The service returned an unexpected response.",
    );
  }
  return value;
}

export const authApi = {
  me: async (signal?: AbortSignal) =>
    user(await request<User>("/auth/me", "GET", undefined, signal)),
  login: async (email: string, password: string) =>
    user(await request<User>("/auth/login", "POST", { email, password })),
  register: async (email: string, password: string) =>
    user(await request<User>("/auth/register", "POST", { email, password })),
  logout: () => request<void>("/auth/logout", "POST"),
  listItems: () => request<Item[]>("/items"),
  createItem: (label: string) => request<Item>("/items", "POST", { label }),
  updateItem: (id: string, label: string) =>
    request<Item>(`/items/${encodeURIComponent(id)}`, "PATCH", { label }),
  deleteItem: (id: string) =>
    request<void>(`/items/${encodeURIComponent(id)}`, "DELETE"),
};
