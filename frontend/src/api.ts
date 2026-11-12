export type SystemStatus = {
  api: "online" | "offline";
  database: "connected" | "unavailable";
  schema: "current" | "outdated" | "unknown";
  version: string | null;
  checkedAt: Date;
};

type Readiness = {
  status: "ready" | "not_ready";
  database: "connected" | "unavailable";
  schema: "current" | "outdated" | "unknown";
};

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

async function liveness(signal: AbortSignal): Promise<string> {
  const response = await fetch("/api/v1/health", { signal, cache: "no-store" });
  const body: unknown = await response.json();
  if (
    !response.ok ||
    !isObject(body) ||
    body.status !== "ok" ||
    body.service !== "ai-life-companion" ||
    typeof body.version !== "string"
  ) {
    throw new Error("Invalid health response");
  }
  return body.version;
}

async function readiness(signal: AbortSignal): Promise<Readiness> {
  const response = await fetch("/api/v1/ready", { signal, cache: "no-store" });
  const body: unknown = await response.json();
  if (
    ![200, 503].includes(response.status) ||
    !isObject(body) ||
    !["ready", "not_ready"].includes(String(body.status)) ||
    !["connected", "unavailable"].includes(String(body.database)) ||
    !["current", "outdated", "unknown"].includes(String(body.schema)) ||
    (response.status === 200 &&
      (body.status !== "ready" ||
        body.database !== "connected" ||
        body.schema !== "current")) ||
    (response.status === 503 &&
      (body.status !== "not_ready" ||
        (body.database === "connected" && body.schema === "current")))
  ) {
    throw new Error("Invalid readiness response");
  }
  return body as Readiness;
}

export async function getSystemStatus(
  signal: AbortSignal,
): Promise<SystemStatus> {
  const [api, db] = await Promise.allSettled([
    liveness(signal),
    readiness(signal),
  ]);
  return {
    api: api.status === "fulfilled" ? "online" : "offline",
    database: db.status === "fulfilled" ? db.value.database : "unavailable",
    schema: db.status === "fulfilled" ? db.value.schema : "unknown",
    version: api.status === "fulfilled" ? api.value : null,
    checkedAt: new Date(),
  };
}
