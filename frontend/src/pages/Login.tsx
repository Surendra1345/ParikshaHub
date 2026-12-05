import { useRef, useState, type FormEvent } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { createAccount, keepSignIn, logIn, resetPassword, safeNext, savedAccount, type SignedIn } from "../account";
import { CodeField, NewPassword } from "../components/AccountFields";

type Mode = "signin" | "create" | "reset";

const titles: Record<Mode, string> = {
  signin: "Sign in",
  create: "Create your account",
  reset: "Set a new password",
};

export function Login() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const asked = params.get("mode");
  const mode: Mode = asked === "create" || asked === "reset" ? asked : "signin";
  const next = safeNext(params.get("next"));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const email = useRef<HTMLInputElement>(null);
  const [typed, setTyped] = useState("");
  const [already] = useState(savedAccount);
  if (already) return <Navigate to={next} replace />;

  function change(to: Mode) {
    setError("");
    setParams({ ...(to !== "signin" && { mode: to }), ...(params.get("next") && { next }) });
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const value = (name: string) => String(data.get(name) ?? "");
    const address = value("email").trim();
    if (mode !== "signin" && value("password") !== value("again")) {
      setError("The two passwords are not the same.");
      return;
    }
    const attempt: Promise<SignedIn> =
      mode === "signin"
        ? logIn(address, value("password"))
        : (mode === "create" ? createAccount : resetPassword)(address, value("password"), value("code"));
    setBusy(true);
    attempt
      .then((who) => { keepSignIn(who); navigate(next, { replace: true }); })
      .catch((e: Error) => setError(e.message))
      .finally(() => setBusy(false));
  }

  return (
    <>
      <h1>{titles[mode]}</h1>
      {next.startsWith("/apply") && (
        <p className="hero">You need an account to apply. Sign in, or create one with your email address.</p>
      )}
      <div className="tabs" role="group" aria-label="Account">
        <button type="button" aria-pressed={mode === "signin"} onClick={() => change("signin")}>Sign in</button>
        <button type="button" aria-pressed={mode === "create"} onClick={() => change("create")}>New here? Create account</button>
      </div>
      {error && <p className="alert" role="alert">{error}</p>}
      <form className="form" onSubmit={submit} key={mode}>
        <label>
          Email address
          <input ref={email} name="email" type="email" required maxLength={200} autoComplete="email"
            defaultValue={typed} onChange={(e) => setTyped(e.target.value)} />
        </label>
        {mode === "signin" ? (
          <label>Password<input name="password" type="password" required autoComplete="current-password" /></label>
        ) : (
          <>
            <CodeField email={() => email.current?.value ?? ""} purpose={mode === "create" ? "register" : "reset"} />
            <NewPassword />
          </>
        )}
        <button type="submit" disabled={busy}>
          {mode === "signin" ? "Sign in" : mode === "create" ? "Create account" : "Save and sign in"}
        </button>
      </form>
      {mode === "signin" && (
        <p><button type="button" className="secondary" onClick={() => change("reset")}>Forgot password</button></p>
      )}
      <p className="muted">Staff do not create accounts here. Use “Staff sign-in” with the login given to you.</p>
    </>
  );
}
