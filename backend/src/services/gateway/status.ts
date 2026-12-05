export type ServiceState = "ready" | "unavailable";

/** Asks every service whether it is ready. One slow or dead service never fails the whole answer. */
export async function serviceStatus(
  services: Record<string, string>,
  timeoutMs = 2000,
): Promise<Record<string, ServiceState>> {
  const entries = await Promise.all(
    Object.entries(services).map(async ([name, url]) => {
      try {
        const response = await fetch(`${url}/ready`, { signal: AbortSignal.timeout(timeoutMs) });
        return [name, response.ok ? "ready" : "unavailable"] as const;
      } catch {
        return [name, "unavailable"] as const;
      }
    }),
  );
  return Object.fromEntries(entries);
}
