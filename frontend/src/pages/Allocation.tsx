import { useCallback, useEffect, useState, type FormEvent } from "react";
import { allocationRequest, badge, canActivate, type Summary } from "../allocation";

const STORAGE = "parikshahub.staff";
const number = (value: number) => value.toLocaleString("en-IN");

export function Allocation() {
  const [token, setToken] = useState(() => sessionStorage.getItem(STORAGE) ?? "");
  const [data, setData] = useState<Summary | null>(null);
  const [cards, setCards] = useState({ queued: 0, issued: 0, revoked: 0 });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    if (!token) return;
    setData(await allocationRequest<Summary>(token, "/summary"));
    setCards(await allocationRequest(token, "/cards/progress"));
    setError("");
  }, [token]);

  useEffect(() => {
    const check = () => refresh().catch((e: Error) => setError(e.message));
    check();
    const timer = setInterval(check, 3000);
    return () => clearInterval(timer);
  }, [refresh]);

  async function act(path: string, body: unknown) {
    setBusy(true);
    setError("");
    try {
      await allocationRequest(token, path, body);
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = String(new FormData(event.currentTarget).get("token"));
    sessionStorage.setItem(STORAGE, value);
    setData(null);
    setToken(value);
  }

  return (
    <>
      <h1>Seat allocation</h1>
      {error && <p className="alert" role="alert">{error}</p>}

      {!data && (
        <form className="form" onSubmit={signIn}>
          <label>
            Staff token
            <input name="token" type="password" required />
            <small>Role sign-in is not built yet.</small>
          </label>
          <button type="submit">Open</button>
        </form>
      )}

      {data && (
        <>
          <p>
            <strong>{number(data.candidates)}</strong> paid candidates · <strong>{number(data.centres)}</strong> centres ·{" "}
            <strong>{number(data.seats)}</strong> seats across 3 shifts
          </p>
          <div className="actions">
            <button className="secondary" disabled={busy} onClick={() => act("/centres/demo", { seed: 1, count: 450 })}>
              Load 450 demo centres
            </button>
            <button disabled={busy || data.centres === 0} onClick={() => act("/runs", {})}>Run allocation</button>
          </div>
          <h2>Admit cards</h2>
          <p>
            <strong>{number(cards.issued)}</strong> issued · <strong>{number(cards.queued)}</strong> waiting ·{" "}
            <strong>{number(cards.revoked)}</strong> replaced
          </p>
          <button disabled={busy || !data.runs.some((r) => r.status === "ACTIVE")} onClick={() => act("/cards/generate", {})}>
            Release admit cards
          </button>
          <h2>Recent runs</h2>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">Run</th><th scope="col">Status</th><th scope="col">Seated</th>
                  <th scope="col">Not seated</th><th scope="col">Outside preferences</th>
                  <th scope="col">Result fingerprint</th><th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>
                {data.runs.map((run) => (
                  <tr key={run.id}>
                    <td>{run.id.slice(0, 8)}</td>
                    <td><span className={`badge ${badge(run.status)}`}>{run.status.toLowerCase()}</span></td>
                    <td>{number(run.seated)}</td>
                    <td>{number(run.unseated)}</td>
                    <td>{number(run.outside_preference)}</td>
                    <td>{run.output_hash?.slice(0, 12) ?? "—"}</td>
                    <td>
                      {canActivate(run) && (
                        <button disabled={busy} onClick={() => act(`/runs/${run.id}/activate`, {})}>Activate</button>
                      )}
                    </td>
                  </tr>
                ))}
                {data.runs.length === 0 && <tr><td colSpan={7} className="muted">No runs yet.</td></tr>}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
