import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { SESSION } from "../staff";
import { allocationRequest, badge, canActivate, type Summary } from "../allocation";

const number = (value: number) => value.toLocaleString("en-IN");

export function Allocation() {
  const [token] = useState(() => sessionStorage.getItem(SESSION) ?? "");
  const [data, setData] = useState<Summary | null>(null);
  const [cards, setCards] = useState({ queued: 0, issued: 0, revoked: 0 });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");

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

  async function act(path: string, body: unknown, success: string) {
    setBusy(true);
    setError("");
    setDone("");
    try {
      await allocationRequest(token, path, body);
      setDone(success);
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const waiting = data?.runs.some((r) => r.status === "REQUESTED") ?? false;

  return (
    <>
      <h1>Seat allocation</h1>
      {error && <p className="alert" role="alert">{error}</p>}
      {done && <p role="status">{done}</p>}

      {!data && (
        <p>
          <Link to="/staff">Sign in as exam controller</Link> to use this page.
        </p>
      )}

      {data && (
        <>
          <p>
            <strong>{number(data.candidates)}</strong> paid candidates · <strong>{number(data.centres)}</strong> centres ·{" "}
            <strong>{number(data.seats)}</strong> seats across 3 shifts
          </p>
          <div className="actions">
            <button className="secondary" disabled={busy} onClick={() => act("/centres/demo", { seed: 1, count: 450 }, "Centres loaded.")}>
              Load 450 demo centres
            </button>
            <button
              disabled={busy || data.centres === 0 || waiting}
              onClick={() => act("/runs", {}, "Run requested. It stays “requested” until the work finishes; then press Activate.")}
            >
              Run allocation
            </button>
          </div>
          {waiting && <p className="muted">A run is still waiting or working. Start another when it has finished.</p>}
          <h2>Admit cards</h2>
          <p>
            <strong>{number(cards.issued)}</strong> issued · <strong>{number(cards.queued)}</strong> waiting ·{" "}
            <strong>{number(cards.revoked)}</strong> replaced
          </p>
          <button disabled={busy || !data.runs.some((r) => r.status === "ACTIVE")} onClick={() => act("/cards/generate", {}, "Release requested. The counts above show the progress.")}>
            Release admit cards
          </button>
          <h2>A centre cannot be used</h2>
          <form
            className="form"
            onSubmit={(event) => {
              event.preventDefault();
              const id = String(new FormData(event.currentTarget).get("centre")).trim().toUpperCase();
              if (window.confirm(`Close centre ${id}? Then run, activate and release to move its candidates.`))
                act(`/centres/${encodeURIComponent(id)}/close`, {}, "Centre closed. Run allocation, activate it and release cards to move its candidates.");
            }}
          >
            <label>Centre code<input name="centre" required maxLength={20} placeholder="C001" /></label>
            <button type="submit" className="secondary" disabled={busy}>Close centre</button>
          </form>
          <p className="muted">
            A new run keeps everyone else in their seat. Only changed cards are withdrawn, and their holders are told.
          </p>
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
                        <button disabled={busy} onClick={() => act(`/runs/${run.id}/activate`, {}, "Run activated. Now release the admit cards.")}>Activate</button>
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
