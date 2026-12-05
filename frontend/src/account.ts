import type { Credentials, NewApplication } from "./applications";

export const STORAGE = "parikshahub.application";

export interface SignedIn extends Credentials {
  registration_no: string;
}

export function savedCandidate(): Credentials | null {
  const value = sessionStorage.getItem(STORAGE);
  return value ? (JSON.parse(value) as Credentials) : null;
}

export function keepCandidate(who: Credentials | null) {
  if (who) sessionStorage.setItem(STORAGE, JSON.stringify(who));
  else sessionStorage.removeItem(STORAGE);
}

async function send<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(`/api/registration${path}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const failure = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    throw new Error(
      typeof failure?.detail === "string" ? sentence(failure.detail) : "Please check the details and try again.",
    );
  }
  return (await response.json()) as T;
}

export const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1) + ".";

export const sendCode = (mobile: string) => send<{ demo_code: string | null }>("/otp", { mobile });
export const register = (application: NewApplication, password: string, otp: string) =>
  send<SignedIn>("/accounts", { application, password, otp });
export const logIn = (registration_no: string, password: string) =>
  send<SignedIn>("/login", { registration_no, password });
export const resetPassword = (body: {
  registration_no: string;
  mobile: string;
  date_of_birth: string;
  password: string;
  otp: string;
}) => send<SignedIn>("/password-reset", body);
