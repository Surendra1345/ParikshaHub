import { useState } from "react";
import { sendCode } from "../account";

/** Mails a code to the address and takes it. */
export function CodeField({ email, purpose }: { email: () => string; purpose: "register" | "reset" }) {
  const [note, setNote] = useState("");

  function ask() {
    const address = email().trim();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(address)) {
      setNote("Enter your email address first.");
      return;
    }
    setNote("Sending…");
    sendCode(address, purpose)
      .then(() =>
        setNote(
          purpose === "reset"
            ? `If ${address} has an account, a code has been mailed to it.`
            : `A mail has been sent to ${address}.`,
        ),
      )
      .catch((e: Error) => setNote(e.message));
  }

  return (
    <>
      <button type="button" className="secondary" onClick={ask}>Mail me a code</button>
      {note && (
        <p role="status">
          {note}{" "}
          {location.hostname === "127.0.0.1" || location.hostname === "localhost" ? (
            <a href="http://127.0.0.1:8025" target="_blank" rel="noreferrer">Open the test mail inbox</a>
          ) : null}
        </p>
      )}
      <label>
        Code from the mail
        <input name="code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} required autoComplete="one-time-code" />
        <small>6 digits, valid for 10 minutes.</small>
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
