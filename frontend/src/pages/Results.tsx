import { useState, type FormEvent } from "react";
import { ResultView, type Result } from "../components/MyResult";
import { findResult } from "../results";
import { postName, usePosts } from "../posts";

/** Result day: no sign-in, and only the results service is needed. */
export function Results() {
  const [data, setData] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const { posts } = usePosts(); // names only; the codes are shown if the list cannot be loaded

  const nameOfPost = (code: string) => {
    const post = posts.find((p) => p.code === code);
    return post ? postName(post) : code;
  };

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setData(null);
    findResult(String(form.get("registration_no")).trim(), String(form.get("date_of_birth")))
      .then((found) => { setData(found); setError(""); })
      .catch((e: Error) => setError(e.message))
      .finally(() => setBusy(false));
  }

  return (
    <>
      <h1>Examination result</h1>
      <form className="form" onSubmit={submit}>
        <label>Registration number<input name="registration_no" required maxLength={20} placeholder="PH26-XXXXXXXX" /></label>
        <label>Date of birth<input name="date_of_birth" type="date" required /></label>
        <button type="submit" disabled={busy}>View result</button>
      </form>
      {error && <p className="alert" role="alert">{error}</p>}
      {data && <ResultView data={data} nameOfPost={nameOfPost} />}
    </>
  );
}
