import type { Result } from "./components/MyResult";

export function lookupProblem(status: number): string {
  if (status === 404) return "No published result matches these details. Check them, or try again after the release time.";
  if (status === 429) return "Too many attempts from this connection. Wait a few seconds and try again.";
  return "The result could not be loaded just now. Please try again.";
}

export async function findResult(registration_no: string, date_of_birth: string): Promise<Result> {
  const response = await fetch("/api/results/results/lookup", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ registration_no, date_of_birth }),
  });
  if (!response.ok) throw new Error(lookupProblem(response.status));
  return (await response.json()) as Result;
}
