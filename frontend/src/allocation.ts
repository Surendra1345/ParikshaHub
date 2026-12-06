export interface Run {
  id: string;
  status: string;
  requested_at: string;
  candidates: number;
  seated: number;
  unseated: number;
  outside_preference: number;
  output_hash: string | null;
}

export interface Summary {
  candidates: number;
  centres: number;
  seats: number;
  runs: Run[];
}

export async function allocationRequest<T>(token: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api/allocation${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: { "x-staff-token": token, "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 401) throw new Error("Sign in as exam controller again.");
  if (response.status === 403) throw new Error("This page is for the exam controller. Sign out and sign in as the controller.");
  if (!response.ok) {
    const failure = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    throw new Error(typeof failure?.detail === "string" ? failure.detail : `Request failed (${response.status}).`);
  }
  return (await response.json()) as T;
}

export const canActivate = (run: Run) => run.status === "COMPLETE";

export const badge = (status: string) =>
  status === "ACTIVE" ? "ready" : status === "INCOMPLETE" ? "unavailable" : "pending";
