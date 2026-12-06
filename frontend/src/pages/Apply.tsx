import { useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { ApiError, keepCandidate, keepSignIn, loadAccount, savedAccount, savedCandidate, signInFirst, signOut, submitApplication } from "../account";
import type { NewApplication } from "../applications";
import { ApplicationForm } from "./ApplicationForm";

export function Apply() {
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const [account] = useState(savedAccount);
  // Read once: after submitting, this page moves on by itself, with a welcome note.
  const [applied] = useState(savedCandidate);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!account) return <Navigate to={signInFirst(pathname + search)} replace />;
  if (applied) return <Navigate to="/dashboard" replace />;

  function submit(details: NewApplication) {
    setBusy(true);
    setError("");
    submitApplication(account!.session, details)
      .then((who) => {
        keepCandidate(who);
        navigate("/dashboard", { state: { welcome: true } });
      })
      .catch((e: Error) => {
        if (e instanceof ApiError && e.status === 401) {
          signOut();
          navigate(signInFirst(pathname + search));
        }
        setError(e.message);
        // Already applied from another device: show that application instead.
        if (e instanceof ApiError && e.status === 409) {
          loadAccount(account!.session).then((now) => {
            if (now.application) { keepSignIn(now); navigate("/dashboard"); }
          }).catch(() => {});
        }
      })
      .finally(() => setBusy(false));
  }

  return (
    <>
      <h1>Apply: Combined Recruitment Examination</h1>
      <p className="muted">Demo only. Use made-up details; no real money is charged.</p>
      <ApplicationForm email={account.email} busy={busy} failure={error} onSubmit={submit} />
    </>
  );
}
