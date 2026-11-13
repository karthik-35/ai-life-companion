import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { getSystemStatus } from "./api";
import type { SystemStatus } from "./api";

export default function App({
  account,
  children,
}: {
  account?: ReactNode;
  children?: ReactNode;
}) {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [checking, setChecking] = useState(true);
  const [checkNumber, setCheckNumber] = useState(0);

  function refresh() {
    setChecking(true);
    setCheckNumber((previous) => previous + 1);
  }

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timeout = window.setTimeout(() => controller.abort(), 5000);
    void getSystemStatus(controller.signal)
      .then((result) => {
        if (active) {
          setStatus(result);
          setChecking(false);
        }
      })
      .finally(() => window.clearTimeout(timeout));
    return () => {
      active = false;
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, [checkNumber]);

  const ready =
    status?.api === "online" &&
    status.database === "connected" &&
    status.schema === "current";
  const headline = checking
    ? "Checking your workspace…"
    : ready
      ? "Your foundation is ready."
      : "Your workspace needs attention.";

  return (
    <div className="shell">
      <aside className="sidebar">
        <a className="brand" href="/" aria-label="AI Life Companion home">
          <span className="brand-mark" aria-hidden="true">
            a<span>l</span>c
          </span>
          <span>
            AI Life
            <br />
            Companion
          </span>
        </a>
        <div className="sidebar-label">YOUR WORKSPACE</div>
        <nav aria-label="Main navigation">
          <a className="nav-item" href="#overview" aria-current="page">
            <span aria-hidden="true">◫</span> Overview
            <span className="nav-arrow" aria-hidden="true">
              ↗
            </span>
          </a>
        </nav>
        <div className="sidebar-bottom">
          <span className="small-orbit" aria-hidden="true">
            ✳
          </span>
          <p>
            A little structure.
            <br />
            Room for what comes next.
          </p>
          <span className="local-label">LOCAL WORKSPACE · M1B</span>
        </div>
      </aside>

      <main id="overview" className="min-w-0">
        <header className="topbar">
          <span>
            Workspace <span className="breadcrumb">/ Overview</span>
          </span>
          {account ?? <span className="milestone-label">MILESTONE 1B</span>}
        </header>
        <div className="page-content">
          <section className="intro" aria-labelledby="page-title">
            <p className="eyebrow">A PLACE TO BEGIN</p>
            <h1 id="page-title">Life, with a little more clarity.</h1>
            <p className="intro-copy">
              Welcome to your companion workspace. A solid foundation for what
              comes next.
            </p>
          </section>

          <section className="hero-card" aria-labelledby="foundation-title">
            <div className="hero-copy">
              <span className="tag">THE FOUNDATION</span>
              <h2 id="foundation-title">
                Small beginnings.
                <br />
                Thoughtful possibilities.
              </h2>
              <p>
                Your local workspace brings the interface, service, and database
                together in one place.
              </p>
              <a className="text-link" href="#system-status">
                View system status <span aria-hidden="true">↘</span>
              </a>
            </div>
            <div className="orbit-art" aria-hidden="true">
              <div className="orbit orbit-one" />
              <div className="orbit orbit-two" />
              <div className="orbit orbit-three" />
              <div className="orbit-core">✳</div>
              <span className="orbit-dot dot-one" />
              <span className="orbit-dot dot-two" />
            </div>
          </section>

          <section
            id="system-status"
            className="system-section"
            aria-labelledby="status-title"
          >
            <div className="section-heading">
              <div>
                <p className="eyebrow">CONNECTED, FROM THE GROUND UP</p>
                <h2 id="status-title">Workspace health</h2>
              </div>
              <button
                type="button"
                className="refresh-button"
                onClick={() => void refresh()}
                disabled={checking}
              >
                <span aria-hidden="true">↻</span>{" "}
                {checking ? "Checking…" : "Refresh status"}
              </button>
            </div>
            <div
              className="status-summary"
              role="status"
              aria-live="polite"
              aria-atomic="true"
            >
              <span
                className={`status-dot ${checking ? "pending" : ready ? "healthy" : "warning"}`}
              />
              <span>{headline}</span>
            </div>
            <div className="status-grid" aria-busy={checking}>
              <StatusCard
                number="01"
                title="Interface"
                description="Your companion workspace"
                value="Available"
                healthy
              />
              <StatusCard
                number="02"
                title="API service"
                description={
                  status?.version
                    ? `Service version ${status.version}`
                    : "The connection behind your workspace"
                }
                value={
                  checking
                    ? "Checking"
                    : status?.api === "online"
                      ? "Online"
                      : "Unavailable"
                }
                healthy={!checking && status?.api === "online"}
                pending={checking}
              />
              <StatusCard
                number="03"
                title="Database"
                description={
                  !checking && status?.schema === "outdated"
                    ? "Schema migration required"
                    : "PostgreSQL · persistent storage"
                }
                value={
                  checking
                    ? "Checking"
                    : status?.database === "connected"
                      ? status.schema === "current"
                        ? "Connected"
                        : "Needs migration"
                      : "Unavailable"
                }
                healthy={
                  !checking &&
                  status?.database === "connected" &&
                  status.schema === "current"
                }
                pending={checking}
              />
            </div>
            {!checking && !ready && (
              <p className="help-text">
                {status?.api === "offline"
                  ? "Unable to reach the API. Check that the local services are running, then refresh."
                  : "The API is online. Check the database connection and apply pending migrations, then refresh."}
              </p>
            )}
            <div className="status-footer">
              <span>Live checks from your local services</span>
              <span>
                {status
                  ? `Last checked ${status.checkedAt.toLocaleTimeString()}`
                  : "Waiting for first check"}
              </span>
            </div>
          </section>

          {children}
          <footer className="page-footer">
            <span>AI Life Companion</span>
            <span>Built one thoughtful step at a time.</span>
          </footer>
        </div>
      </main>
    </div>
  );
}

function StatusCard({
  number,
  title,
  description,
  value,
  healthy,
  pending = false,
}: {
  number: string;
  title: string;
  description: string;
  value: string;
  healthy: boolean;
  pending?: boolean;
}) {
  return (
    <article className="status-card" aria-label={`${title}: ${value}`}>
      <div className="card-top">
        <span className="card-number">{number}</span>
        <span className="card-icon" aria-hidden="true">
          {number === "01" ? "▣" : number === "02" ? "⌘" : "▤"}
        </span>
      </div>
      <h3>{title}</h3>
      <p>{description}</p>
      <span
        className={`status-pill ${pending ? "pill-pending" : healthy ? "pill-healthy" : "pill-warning"}`}
      >
        <span className="status-dot" />
        {value}
      </span>
    </article>
  );
}
