import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "./App";
import { live, mockResponses } from "./test/responses";

describe("foundation dashboard", () => {
  it("renders the workspace and checks real service endpoints", async () => {
    const fetch = mockResponses();
    render(<App />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Life, with a little more clarity.",
    );
    expect(
      await screen.findByText("Your foundation is ready."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("article", { name: "API service: Online" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("article", { name: "Database: Connected" }),
    ).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith(
      "/api/v1/ready",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
  });

  it("shows a loading state while checks are pending", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise(() => {})),
    );
    render(<App />);
    expect(screen.getByRole("button", { name: "Checking…" })).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Checking your workspace…",
    );
  });

  it("reports network failures without showing a ready state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new TypeError("Network unavailable")),
    );
    render(<App />);
    expect(
      await screen.findByText("Your workspace needs attention."),
    ).toBeInTheDocument();
    expect(screen.getByText(/Unable to reach the API/)).toBeInTheDocument();
    expect(
      screen.getByRole("article", { name: "API service: Unavailable" }),
    ).toBeInTheDocument();
  });

  it("keeps API liveness separate from database readiness", async () => {
    mockResponses(
      live,
      { status: "not_ready", database: "unavailable", schema: "unknown" },
      503,
    );
    render(<App />);
    expect(
      await screen.findByRole("article", { name: "API service: Online" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("article", { name: "Database: Unavailable" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/The API is online/)).toBeInTheDocument();
  });

  it("shows migration status for a reachable but outdated database", async () => {
    mockResponses(
      live,
      { status: "not_ready", database: "connected", schema: "outdated" },
      503,
    );
    render(<App />);
    expect(
      await screen.findByRole("article", { name: "Database: Needs migration" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Schema migration required")).toBeInTheDocument();
  });

  it("allows retrying a failed connection", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Offline")));
    const user = userEvent.setup();
    render(<App />);
    await screen.findByText("Your workspace needs attention.");
    const fetch = mockResponses();
    await user.click(screen.getByRole("button", { name: "Refresh status" }));
    expect(
      await screen.findByText("Your foundation is ready."),
    ).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("aborts pending checks when unmounted", async () => {
    const signals: AbortSignal[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((_url: string, init: RequestInit) => {
        signals.push(init.signal as AbortSignal);
        return new Promise(() => {});
      }),
    );
    const { unmount } = render(<App />);
    unmount();
    await waitFor(() =>
      expect(signals.every((signal) => signal.aborted)).toBe(true),
    );
  });

  it("recovers after database failure when the user refreshes", async () => {
    mockResponses(
      live,
      { status: "not_ready", database: "unavailable", schema: "unknown" },
      503,
    );
    const user = userEvent.setup();
    render(<App />);
    await screen.findByRole("article", { name: "Database: Unavailable" });
    mockResponses();
    await user.click(screen.getByRole("button", { name: "Refresh status" }));
    expect(
      await screen.findByText("Your foundation is ready."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("article", { name: "Database: Connected" }),
    ).toBeInTheDocument();
  });
});
