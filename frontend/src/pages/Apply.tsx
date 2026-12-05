import { useCallback, useEffect, useState, type FormEvent } from "react";
import { apply, districts, feeState, loadApplication, payFee, type Application, type Credentials } from "../applications";

const STORAGE = "parikshahub.application";

function saved(): Credentials | null {
  const value = sessionStorage.getItem(STORAGE);
  return value ? (JSON.parse(value) as Credentials) : null;
}

const message = (error: unknown) => (error instanceof Error ? error.message : "Something went wrong.");

export function Apply() {
  const [who, setWho] = useState(saved);
  const [application, setApplication] = useState<Application | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    if (who) setApplication(await loadApplication(who));
  }, [who]);

  useEffect(() => {
    const check = () => refresh().catch((e) => setError(message(e)));
    check();
    const timer = setInterval(check, 3000);
    return () => clearInterval(timer);
  }, [refresh]);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const preferences = [0, 1, 2].map((i) => String(form.get(`district${i}`)));
    if (new Set(preferences).size !== 3) {
      setError("Choose three different districts.");
      return;
    }
    run(async () => {
      const created = await apply({
        name: String(form.get("name")),
        date_of_birth: String(form.get("dob")),
        district_preferences: preferences,
      });
      sessionStorage.setItem(STORAGE, JSON.stringify(created));
      setWho(created);
    });
  }

  function startAgain() {
    sessionStorage.removeItem(STORAGE);
    setApplication(null);
    setError("");
    setWho(null);
  }

  return (
    <>
      <h1>Application and fee</h1>
      <p className="muted">Demo only. Use made-up details; no real money is charged.</p>
      {error && <p className="alert" role="alert">{error}</p>}

      {!who && (
        <form className="form" onSubmit={submit}>
          <label>Full name<input name="name" required maxLength={100} /></label>
          <label>Date of birth<input name="dob" type="date" required max="2010-12-31" /></label>
          {[0, 1, 2].map((i) => (
            <label key={i}>
              District preference {i + 1}
              <select name={`district${i}`} defaultValue={districts[i]}>
                {districts.map((d) => <option key={d}>{d}</option>)}
              </select>
            </label>
          ))}
          <button type="submit" disabled={busy}>Submit application</button>
        </form>
      )}

      {who && application && (
        <section aria-live="polite">
          <h2>{application.name}</h2>
          <p className="muted">Application number: {who.applicant_id}</p>
          {feeState(application) === "paid" && <p><span className="badge ready">Fee paid · application confirmed</span></p>}
          {feeState(application) === "waiting" && (
            <p><span className="badge pending">Waiting for the payment gateway</span> Please do not pay again.</p>
          )}
          {feeState(application) === "unpaid" && (
            <>
              <p><span className="badge unavailable">Fee not paid</span></p>
              <button disabled={busy} onClick={() => run(async () => { await payFee(who); await refresh(); })}>
                Pay ₹500
              </button>
            </>
          )}
          {application.payments.length > 0 && (
            <div className="table-scroll">
              <table>
                <thead><tr><th scope="col">Order</th><th scope="col">Amount</th><th scope="col">Status</th></tr></thead>
                <tbody>
                  {application.payments.map((p) => (
                    <tr key={p.order_id}>
                      <td>{p.order_id.slice(0, 16)}…</td>
                      <td>₹{p.amount_paise / 100}</td>
                      <td>
                        {p.status.replaceAll("_", " ").toLowerCase()}
                        {application.refunds.some((r) => r.order_id === p.order_id) && " (refund raised)"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <button onClick={startAgain}>Start another application</button>
        </section>
      )}
    </>
  );
}
