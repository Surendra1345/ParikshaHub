import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

interface Order { order_id: string; amount_paise: number; status: "SUCCESS" | "FAILED" | "PENDING" }

async function gateway(orderId: string, outcome?: string): Promise<Order> {
  const response = await fetch(`/gateway-checkout/${encodeURIComponent(orderId)}`, outcome
    ? { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ outcome }) }
    : undefined);
  if (!response.ok) throw new Error("The payment page is not ready. Wait a minute and open it again from your dashboard.");
  return (await response.json()) as Order;
}

/** The simulated bank's side of a payment. It asks for no card or account details. */
export function Pay() {
  const { orderId = "" } = useParams();
  const [order, setOrder] = useState<Order | null>(null);
  const [method, setMethod] = useState("UPI");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  useEffect(() => {
    gateway(orderId).then(setOrder).catch((e: Error) => setError(e.message));
  }, [orderId]);

  const choose = (outcome: string) =>
    gateway(orderId, outcome)
      .then((o) => { setOrder(o); setPending(o.status === "PENDING"); setError(""); })
      .catch((e: Error) => setError(e.message));

  return (
    <section className="panel">
      <h1>Test payment gateway</h1>
      <p className="alert">This is a simulator. No money moves, and you must not enter card or bank details anywhere.</p>
      {error && <p className="alert" role="alert">{error}</p>}
      {order && (
        <>
          <p>Amount <strong>₹{order.amount_paise / 100}</strong><br /><small className="muted">Transaction {order.order_id}</small></p>
          {order.status === "PENDING" && (
            <>
              <fieldset>
                <legend>Pay using</legend>
                {["UPI", "Debit or credit card", "Net banking"].map((m) => (
                  <label className="check" key={m}><input type="radio" name="method" checked={method === m} onChange={() => setMethod(m)} />{m}</label>
                ))}
              </fieldset>
              <p>Choose what the bank does with this {method} payment:</p>
              <div className="actions">
                <button onClick={() => choose("SUCCESS")}>Approve</button>
                <button className="secondary" onClick={() => choose("FAILED")}>Decline</button>
                <button className="secondary" onClick={() => choose("PENDING")}>Leave pending</button>
              </div>
              {pending && <p role="status">Left pending. The portal keeps checking; you can come back and approve or decline.</p>}
            </>
          )}
          {order.status === "SUCCESS" && <p><span className="badge ready">Payment approved</span></p>}
          {order.status === "FAILED" && <p><span className="badge unavailable">Payment declined</span></p>}
        </>
      )}
      <p><Link className="button" to="/dashboard">Return to my application</Link></p>
    </section>
  );
}
