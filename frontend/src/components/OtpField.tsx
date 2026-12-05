import { useState } from "react";
import { sendCode } from "../account";

/** Asks for a code and takes it. This demonstration has no SMS, so the code is shown here. */
export function OtpField({ mobile }: { mobile: () => string }) {
  const [note, setNote] = useState("");

  function ask() {
    sendCode(mobile())
      .then(({ demo_code }) =>
        setNote(demo_code ? `Demo SMS (no real message is sent): your code is ${demo_code}` : "Code sent."),
      )
      .catch((e: Error) => setNote(e.message));
  }

  return (
    <>
      <button type="button" className="secondary" onClick={ask}>Send one-time code</button>
      {note && <p role="status">{note}</p>}
      <label>
        One-time code
        <input name="otp" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} required autoComplete="one-time-code" />
        <small>6 digits, valid for 5 minutes.</small>
      </label>
    </>
  );
}

export function NewPassword() {
  return (
    <>
      <label>
        Choose a password
        <input name="password" type="password" minLength={8} maxLength={100} required autoComplete="new-password" />
        <small>At least 8 characters. Do not reuse a password you use elsewhere.</small>
      </label>
      <label>Type it again<input name="again" type="password" required autoComplete="new-password" /></label>
    </>
  );
}
