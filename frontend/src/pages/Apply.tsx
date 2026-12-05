import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { keepCandidate, register, savedCandidate } from "../account";
import type { NewApplication } from "../applications";
import { NewPassword, OtpField } from "../components/OtpField";
import { ApplicationForm } from "./ApplicationForm";

export function Apply() {
  const navigate = useNavigate();
  const [details, setDetails] = useState<NewApplication | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (savedCandidate()) return <Navigate to="/dashboard" replace />;

  function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const password = String(data.get("password"));
    if (password !== data.get("again")) {
      setError("The two passwords are not the same.");
      return;
    }
    setBusy(true);
    register(details!, password, String(data.get("otp")))
      .then((who) => {
        keepCandidate(who);
        navigate("/dashboard", { state: { welcome: true } });
      })
      .catch((e: Error) => setError(e.message))
      .finally(() => setBusy(false));
  }

  return (
    <>
      <h1>Combined Recruitment Examination: application</h1>
      <p className="muted">
        Demo only. Use made-up details; no real money is charged. Already registered? <Link to="/login">Sign in</Link>.
      </p>
      <div hidden={details !== null}>
        <ApplicationForm busy={busy} onSubmit={(d) => { setDetails(d); window.scrollTo(0, 0); }} />
      </div>
      {details && (
        <section className="panel">
          <h2>Verify your mobile and set a password</h2>
          <p className="muted">Mobile number {details.mobile}. Your application is submitted when this step succeeds.</p>
          {error && <p className="alert" role="alert">{error}</p>}
          <form className="form" onSubmit={create}>
            <OtpField mobile={() => details.mobile} />
            <NewPassword />
            <div className="actions">
              <button type="button" className="secondary" onClick={() => setDetails(null)}>Back to the form</button>
              <button type="submit" disabled={busy}>Submit application</button>
            </div>
          </form>
        </section>
      )}
    </>
  );
}
