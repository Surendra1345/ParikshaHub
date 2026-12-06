import type { Credentials, NewApplication } from "./applications";

/** The signed-in account. */
export const ACCOUNT = "parikshahub.account";
/** The keys of the account's application, which the other services check. */
export const STORAGE = "parikshahub.application";

export interface Account {
  session: string;
  email: string;
}

export interface Applied extends Credentials {
  registration_no: string;
}

export interface SignedIn extends Account {
  application: Applied | null;
}

function read<T>(key: string): T | null {
  const value = sessionStorage.getItem(key);
  return value ? (JSON.parse(value) as T) : null;
}

function keep(key: string, value: unknown) {
  if (value) sessionStorage.setItem(key, JSON.stringify(value));
  else sessionStorage.removeItem(key);
}

export const savedAccount = () => read<Account>(ACCOUNT);
export const savedCandidate = () => read<Credentials>(STORAGE);
export const keepCandidate = (who: Credentials | null) => keep(STORAGE, who);

export function keepSignIn({ session, email, application }: SignedIn) {
  keep(ACCOUNT, { session, email });
  keep(STORAGE, application);
}

export function signOut() {
  keep(ACCOUNT, null);
  keep(STORAGE, null);
}

/** Only a page of this site may be returned to after signing in. */
export function safeNext(next: string | null): string {
  return next && /^\/(?![/\\])/.test(next) ? next : "/dashboard";
}

export const signInFirst = (next: string) => `/login?next=${encodeURIComponent(next)}`;

export const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1) + ".";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function call<T>(path: string, body?: unknown, session?: string): Promise<T> {
  const response = await fetch(`/api/registration${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: { "content-type": "application/json", ...(session && { "x-account-token": session }) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const failure = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    throw new ApiError(
      typeof failure?.detail === "string" ? sentence(failure.detail) : "Please check the details and try again.",
      response.status,
    );
  }
  return (await response.json()) as T;
}

export const sendCode = (email: string, purpose: "register" | "reset") =>
  call<{ sent: boolean }>("/accounts/code", { email, purpose });
export const createAccount = (email: string, password: string, code: string) =>
  call<SignedIn>("/accounts", { email, password, code });
export const logIn = (email: string, password: string) => call<SignedIn>("/accounts/login", { email, password });
export const resetPassword = (email: string, password: string, code: string) =>
  call<SignedIn>("/accounts/password", { email, password, code });
export const loadAccount = (session: string) => call<SignedIn>("/account", undefined, session);
export const submitApplication = (session: string, application: NewApplication) =>
  call<Applied>("/account/application", application, session);
