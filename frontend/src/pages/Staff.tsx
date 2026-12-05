import { useState, type FormEvent } from "react";
import { Controller, Department, Expert, Finance, Scanning } from "../components/StaffPanels";
import { remember, savedSignIn, signIn, type SignedIn } from "../staff";

const PANELS: Record<string, { title: string; panel: (props: { session: string }) => React.ReactNode }> = {
  controller: { title: "Exam controller", panel: Controller },
  expert: { title: "Subject expert", panel: Expert },
  scanning: { title: "Scanning operator", panel: Scanning },
  finance: { title: "Finance", panel: Finance },
  department: { title: "Recruiting department", panel: Department },
};

export function Staff() {
  const [who, setWho] = useState<SignedIn | null>(savedSignIn);
  const [error, setError] = useState("");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    signIn(String(data.get("email")), String(data.get("password")))
      .then((signed) => { remember(signed); setWho(signed); setError(""); })
      .catch((e: Error) => setError(e.message));
  }

  if (!who) {
    return (
      <>
        <h1>Staff sign-in</h1>
        {error && <p className="alert" role="alert">{error}</p>}
        <form className="form" onSubmit={submit}>
          <label>
            Staff email
            <input name="email" type="email" required maxLength={200} autoComplete="username" placeholder="controller@parikshahub.test" />
            <small>Given to you by the board. There is no staff sign-up.</small>
          </label>
          <label>Password<input name="password" type="password" required /></label>
          <button type="submit">Sign in</button>
        </form>
      </>
    );
  }

  const role = PANELS[who.role];
  const Panel = role.panel;
  return (
    <>
      <h1>{role.title}</h1>
      <p className="muted">
        Signed in as <strong>{who.email}</strong>{" "}
        <button className="secondary" onClick={() => { remember(null); setWho(null); }}>Sign out</button>
      </p>
      <Panel session={who.session} />
    </>
  );
}
