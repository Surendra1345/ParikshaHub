export const SESSION = "parikshahub.staff";
export const ROLE = "parikshahub.role";

export interface SignedIn {
  email: string;
  role: string;
  scope: string | null;
  session: string;
}

export async function signIn(email: string, password: string): Promise<SignedIn> {
  const response = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (response.status === 401) throw new Error("Wrong email or password.");
  if (!response.ok) throw new Error("Sign-in is not available.");
  return (await response.json()) as SignedIn;
}

export function savedSignIn(): SignedIn | null {
  const value = sessionStorage.getItem(ROLE);
  return value ? (JSON.parse(value) as SignedIn) : null;
}

export function remember(who: SignedIn | null) {
  if (who) {
    sessionStorage.setItem(ROLE, JSON.stringify(who));
    sessionStorage.setItem(SESSION, who.session);
  } else {
    sessionStorage.removeItem(ROLE);
    sessionStorage.removeItem(SESSION);
  }
}

export async function staffRequest<T>(session: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: { "x-staff-token": session, "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 401) throw new Error("Your sign-in has ended. Sign out and sign in again.");
  if (response.status === 403) throw new Error("Your role may not do this.");
  if (!response.ok) {
    const failure = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    throw new Error(typeof failure?.detail === "string" ? failure.detail : `Request failed (${response.status}).`);
  }
  return (await response.json()) as T;
}

/** "A, AC, X ..." typed or pasted by the expert, as the list the service wants. */
export const parseKey = (text: string) => text.toUpperCase().split(/[\s,]+/).filter(Boolean);

export const QUESTIONS = 75;
