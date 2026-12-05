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

export interface QuestionRow {
  question: number;
  yours: string;
  accepted: string;
  marks: number;
}

/** The same rules the scoring service uses: +1, -0.25, 0 if blank, +1 to all for a dropped question. */
export function questionRows(answers: string, accepted: string): QuestionRow[] {
  const key = accepted.split(" ");
  return [...answers].map((answer, i) => {
    const right = key[i] ?? "";
    const marks = right === "X" ? 1 : answer === "-" ? 0 : answer !== "*" && right.includes(answer) ? 1 : -0.25;
    return {
      question: i + 1,
      yours: answer === "-" ? "Blank" : answer === "*" ? "More than one" : answer,
      accepted: right === "X" ? "Dropped" : [...right].join(" or "),
      marks,
    };
  });
}
