import { useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { keepCandidate, logIn, resetPassword, type SignedIn } from "../account";
import { NewPassword, OtpField } from "../components/OtpField";

export function Login() {
  const navigate = useNavigate();
  const [forgot, setForgot] = useState(false);
  const [error, setError] = useState("");
  const mobile = useRef<HTMLInputElement>(null);

  function finish(attempt: Promise<SignedIn>) {
    attempt
      .then((who) => { keepCandidate(who); navigate("/dashboard"); })
      .catch((e: Error) => setError(e.message));
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const value = (name: string) => String(data.get(name) ?? "").trim();
    if (!forgot) return finish(logIn(value("registration_no"), value("password")));
    if (value("password") !== value("again")) return setError("The two passwords are not the same.");
    finish(resetPassword({
      registration_no: value("registration_no"), mobile: value("mobile"),
      date_of_birth: value("date_of_birth"), password: value("password"), otp: value("otp"),
    }));
  }

  return (
    <>
      <h1>{forgot ? "Set a new password" : "Candidate sign-in"}</h1>
      {error && <p className="alert" role="alert">{error}</p>}
      <form className="form" onSubmit={submit} key={forgot ? "reset" : "login"}>
        <label>Registration number<input name="registration_no" required maxLength={20} placeholder="PH26-XXXXXXXX" /></label>
        {forgot ? (
          <>
            <label>Registered mobile number<input ref={mobile} name="mobile" required pattern="[6-9][0-9]{9}" maxLength={10} /></label>
            <label>Date of birth<input name="date_of_birth" type="date" required /></label>
            <OtpField mobile={() => mobile.current?.value ?? ""} />
            <NewPassword />
          </>
        ) : (
          <label>Password<input name="password" type="password" required autoComplete="current-password" /></label>
        )}
        <button type="submit">{forgot ? "Save and sign in" : "Sign in"}</button>
      </form>
      <p>
        <button className="secondary" onClick={() => { setForgot(!forgot); setError(""); }}>
          {forgot ? "Back to sign-in" : "Forgot password"}
        </button>
      </p>
      <p>New candidate? <Link to="/posts">See the posts and apply</Link>.</p>
    </>
  );
}
