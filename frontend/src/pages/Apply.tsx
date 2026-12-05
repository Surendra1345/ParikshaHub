import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  apply, feeState, loadApplication, payFee, summary,
  type Application, type Credentials, type NewApplication,
} from "../applications";
import { AdmitCard } from "../components/AdmitCard";
import { MyResult } from "../components/MyResult";
import { postName, usePosts } from "../posts";
import { ApplicationForm, Details } from "./ApplicationForm";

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
  const { posts } = usePosts();
  const [params, setParams] = useSearchParams();
  const wantsAnother = params.has("post");
  const nameOfPost = (code: string) => {
    const post = posts.find((p) => p.code === code);
    return post ? postName(post) : code;
  };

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

  function submit(details: NewApplication) {
    run(async () => {
      const created = await apply(details);
      setParams({}, { replace: true });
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
      <h1>Combined Recruitment Examination: application</h1>
      <p className="muted">Demo only. Use made-up details; no real money is charged.</p>
      {error && <p className="alert" role="alert">{error}</p>}

      {!who && <ApplicationForm busy={busy} onSubmit={submit} />}

      {who && application && wantsAnother && (
        <p className="alert" role="status">
          You already submitted an application in this tab. To apply for the post you just chose, use “Start another
          application” below.
        </p>
      )}
      {who && application && (
        <section aria-live="polite">
          <h2>Application received</h2>
          <p className="muted">Application number: {who.applicant_id}</p>
          <h3>Fee</h3>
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
          {feeState(application) === "paid" && <AdmitCard who={who} />}
          {feeState(application) === "paid" && <MyResult who={who} nameOfPost={nameOfPost} />}
          <h3>Your details</h3>
          <Details rows={summary(application, nameOfPost)} />
          <button className="secondary" onClick={startAgain}>Start another application</button>
        </section>
      )}
    </>
  );
}
