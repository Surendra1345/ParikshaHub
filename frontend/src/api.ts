export type ServiceState = "ready" | "unavailable";
export type SystemState = Record<string, ServiceState>;

export async function fetchStatus(signal?: AbortSignal): Promise<SystemState> {
  const response = await fetch("/api/status", { signal });
  if (!response.ok) throw new Error(`Status request failed (${response.status})`);
  return parseStatus(await response.json());
}

/** Anything that is not clearly "ready" is shown as unavailable. */
export function parseStatus(body: unknown): SystemState {
  if (typeof body !== "object" || body === null || Array.isArray(body)) {
    throw new Error("Unexpected status response");
  }
  return Object.fromEntries(
    Object.entries(body).map(([name, state]) => [name, state === "ready" ? "ready" : "unavailable"]),
  );
}
