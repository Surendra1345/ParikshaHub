import { useCallback, useEffect, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { savedAccount, savedCandidate, signInFirst, signOut } from "../account";
import { feeState, loadApplication, payFee, summary, type Application } from "../applications";
import { AdmitCard } from "../components/AdmitCard";
import { Messages } from "../components/Messages";
import { MyResult } from "../components/MyResult";
import { postName, usePosts } from "../posts";
import { Details } from "./ApplicationForm";

const when = (value: string) => new Date(value).toLocaleString("en-IN");

export function Dashboard() {
  const [who] = useState(savedCandidate);
  const [account] = useState(savedAccount);
  const [application, setApplication] = useState<Application | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const { posts } = usePosts();
  const navigate = useNavigate();
  const welcome = useLocation().state?.welcome;

  const refresh = useCallback(
    () =>
      who
        ? loadApplication(who)
            .then((a) => { setApplication(a); setError(""); })
            .catch(() => setError("Your application could not be loaded just now. It will be tried again."))
        : undefined,
    [who],
  );

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 4000);
    return () => clearInterval(timer);
  }, [refresh]);

  if (!account) return <Navigate to={signInFirst("/dashboard")} replace />;

  const leave = () => { signOut(); navigate("/login"); };
  const header = (
    <p className="muted">
      Signed in as <strong>{account.email}</strong>{" "}
      <button className="secondary" onClick={leave}>Sign out</button>
    </p>
  );

  if (!who) {
    return (
      <>
        <h1>My account</h1>
        {header}
        <section className="hero">
          <h2>You have not applied yet</h2>
          <p>Choose a post, fill in the application and pay the fee. Everything will then appear here.</p>
          <p><Link className="button" to="/posts">See the posts and apply</Link></p>
        </section>
      </>
    );
  }

  const nameOfPost = (code: string) => {
    const post = posts.find((p) => p.code === code);
    return post ? postName(post) : code;
  };

  function pay() {
    setBusy(true);
    payFee(who!)
      .then(({ order_id, status }) => (status === "CAPTURED" ? refresh() : navigate(`/pay/${order_id}`)))
      .catch((e: Error) => setError(e.message))
      .finally(() => setBusy(false));
  }

  const fee = application ? feeState(application) : null;
  const open = application?.payments.find((p) => p.status === "PENDING" || p.status === "CREATED");

  return (
    <>
      <h1>My account</h1>
      {header}
      {error && <p className="alert" role="alert">{error}</p>}
      {application && (
        <>
          {application.registration_no && (
            <section className="hero">
              <p>Registration number <strong>{application.registration_no}</strong></p>
              {welcome && <p><strong>Application submitted.</strong> Now pay the fee below. Keep this registration number: it also opens the result page.</p>}
              <p className="muted">{application.name} · applied {when(application.applied_at)}</p>
            </section>
          )}

          <h2>1. Application <span className="badge ready">Submitted</span></h2>
          <details>
            <summary>View the submitted details</summary>
            <Details rows={summary(application, nameOfPost)} />
          </details>

          <h2>
            2. Examination fee{" "}
            {fee === "paid" && <span className="badge ready">Paid</span>}
            {fee === "waiting" && <span className="badge pending">Awaiting confirmation</span>}
            {fee === "unpaid" && <span className="badge unavailable">Not paid</span>}
          </h2>
          {fee === "unpaid" && (
            <>
              {application.payments.some((p) => p.status === "FAILED") && (
                <p className="alert" role="status">The last attempt failed. You may try again.</p>
              )}
              <button disabled={busy} onClick={pay}>Pay ₹500</button>
            </>
          )}
          {fee === "waiting" && open && (
            <>
              <p className="alert" role="status">
                We are checking this payment with the gateway. <strong>Do not pay again</strong>: if money left your account
                twice, the second amount is refunded automatically.
              </p>
              <p><Link to={`/pay/${open.order_id}`}>Return to the payment page</Link></p>
            </>
          )}
          {fee === "paid" && <p><Link to="/receipt">View and print the fee receipt</Link></p>}
          {application.payments.length > 0 && (
            <div className="table-scroll">
              <table>
                <thead><tr><th scope="col">Transaction</th><th scope="col">Amount</th><th scope="col">Status</th></tr></thead>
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

          <h2>3. Admit card</h2>
          {fee === "paid" ? <AdmitCard who={who} /> : <p className="muted">Available after the fee is paid.</p>}
          <h2>4. Result</h2>
          {fee === "paid" ? <MyResult who={who} nameOfPost={nameOfPost} /> : <p className="muted">Available after the examination.</p>}
          {fee === "paid" && <Messages who={who} />}
        </>
      )}
    </>
  );
}
