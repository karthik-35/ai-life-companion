import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import type { FormEvent } from "react";
import App from "./App";
import ChatApp from "./ChatApp";
import { AuthError, authApi } from "./auth-api";
import type { User } from "./auth-api";
import PrivateItems from "./PrivateItems";
import "./auth.css";

function navigate(path: "/" | "/login" | "/register", replace = false) {
  if (window.location.pathname === path) return;
  window.history[replace ? "replaceState" : "pushState"]({}, "", path);
  window.dispatchEvent(new PopStateEvent("popstate"));
}
function subscribe(callback: () => void) {
  window.addEventListener("popstate", callback);
  return () => window.removeEventListener("popstate", callback);
}

export default function AuthApp() {
  const path = useSyncExternalStore(subscribe, () => window.location.pathname);
  const [user, setUser] = useState<User | null>(null);
  const [status, setStatus] = useState<
    "loading" | "anonymous" | "authenticated" | "error"
  >("loading");
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [loggingOut, setLoggingOut] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    void authApi
      .me(controller.signal)
      .then((value) => {
        if (active) {
          setUser(value);
          setStatus("authenticated");
        }
      })
      .catch((cause: unknown) => {
        if (!active) return;
        if (cause instanceof AuthError && cause.status === 401)
          setStatus("anonymous");
        else {
          setStatus("error");
          setError("Unable to restore your session. Please try again.");
        }
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [reload]);

  useEffect(() => {
    function revalidate() {
      if (status !== "authenticated") return;
      setUser(null);
      setStatus("loading");
      setReload((value) => value + 1);
    }
    function pageShown(event: PageTransitionEvent) {
      if (event.persisted) revalidate();
    }
    window.addEventListener("focus", revalidate);
    window.addEventListener("pageshow", pageShown);
    return () => {
      window.removeEventListener("focus", revalidate);
      window.removeEventListener("pageshow", pageShown);
    };
  }, [status]);

  useEffect(() => {
    if (status === "anonymous" && path !== "/login" && path !== "/register")
      navigate("/login", true);
    if (status === "authenticated" && path !== "/") navigate("/", true);
  }, [path, status]);

  const expired = useCallback(() => {
    setUser(null);
    setStatus("anonymous");
    setError("");
    navigate("/login", true);
  }, []);

  function signedIn(value: User) {
    setUser(value);
    setStatus("authenticated");
    setError("");
    navigate("/", true);
  }
  async function logout() {
    setLoggingOut(true);
    setError("");
    try {
      await authApi.logout();
      expired();
    } catch (cause) {
      if (cause instanceof AuthError && cause.status === 401) expired();
      else setError("Sign out could not be confirmed. Please try again.");
    } finally {
      setLoggingOut(false);
    }
  }

  if (
    status === "loading" ||
    (status === "anonymous" && path !== "/login" && path !== "/register") ||
    (status === "authenticated" && path !== "/")
  )
    return (
      <main className="auth-page">
        <p role="status">Restoring your session…</p>
      </main>
    );
  if (status === "error")
    return (
      <main className="auth-page">
        <div className="auth-card">
          <p role="alert">{error}</p>
          <button
            onClick={() => {
              setStatus("loading");
              setReload((n) => n + 1);
            }}
          >
            Retry session
          </button>
        </div>
      </main>
    );
  if (!user || status !== "authenticated")
    return (
      <AuthForm
        key={path}
        register={path === "/register"}
        onSuccess={signedIn}
      />
    );
  return (
    <ChatApp
      key={user.id}
      onExpired={expired}
      workspace={
        <App>
          <PrivateItems onExpired={expired} />
        </App>
      }
      account={
        <div className="account-controls">
          <span>{user.email}</span>
          <button onClick={() => void logout()} disabled={loggingOut}>
            {loggingOut ? "Signing out…" : "Sign out"}
          </button>
          {error && <span role="alert">{error}</span>}
        </div>
      }
    />
  );
}

function AuthForm({
  register,
  onSuccess,
}: {
  register: boolean;
  onSuccess: (value: User) => void;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      onSuccess(
        await (register
          ? authApi.register(email, password)
          : authApi.login(email, password)),
      );
    } catch (cause) {
      setError(
        cause instanceof AuthError
          ? cause.message
          : "Unable to sign in. Please try again.",
      );
    } finally {
      setBusy(false);
      setPassword("");
    }
  }
  return (
    <main className="auth-page">
      <section className="auth-card" aria-labelledby="auth-title">
        <a
          className="auth-brand"
          href="/login"
          onClick={(event) => {
            event.preventDefault();
            navigate("/login");
          }}
        >
          alc <span>AI Life Companion</span>
        </a>
        <p className="eyebrow">YOUR PERSONAL WORKSPACE</p>
        <h1 id="auth-title">
          {register ? "Create your account" : "Welcome back"}
        </h1>
        <p>
          {register
            ? "A private place to begin."
            : "Sign in to your companion workspace."}
        </p>
        <form onSubmit={(event) => void submit(event)}>
          <label htmlFor="auth-email">Email</label>
          <input
            id="auth-email"
            name="email"
            type="email"
            autoComplete="username"
            required
            maxLength={254}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            disabled={busy}
          />
          <label htmlFor="auth-password">Password</label>
          <input
            id="auth-password"
            name="password"
            type="password"
            autoComplete={register ? "new-password" : "current-password"}
            required
            minLength={register ? 15 : 1}
            maxLength={128}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            disabled={busy}
            aria-describedby={register ? "password-hint" : undefined}
          />
          {register && (
            <small id="password-hint">
              Use 15–128 characters. Spaces and password managers are welcome.
            </small>
          )}
          {error && <p role="alert">{error}</p>}
          <button type="submit" disabled={busy}>
            {busy ? "Please wait…" : register ? "Create account" : "Sign in"}
          </button>
        </form>
        <p className="auth-alternative">
          {register ? "Already have an account? " : "New here? "}
          <a
            href={register ? "/login" : "/register"}
            onClick={(event) => {
              event.preventDefault();
              navigate(register ? "/login" : "/register");
            }}
          >
            {register ? "Sign in" : "Create an account"}
          </a>
        </p>
      </section>
    </main>
  );
}
