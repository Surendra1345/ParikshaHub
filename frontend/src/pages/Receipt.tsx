import { useEffect, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { savedCandidate } from "../account";
import { loadApplication, type Application } from "../applications";
import { Details } from "./ApplicationForm";

export function Receipt() {
  const [who] = useState(savedCandidate);
  const [application, setApplication] = useState<Application | null>(null);

  useEffect(() => {
    if (who) loadApplication(who).then(setApplication).catch(() => setApplication(null));
  }, [who]);

  if (!who) return <Navigate to="/login" replace />;
  const paid = application?.payments.find((p) => p.status === "CAPTURED");

  return (
    <>
      <h1>Examination fee receipt</h1>
      <p className="muted">Saptagiri State Recruitment Board (fictional). Demonstration receipt; no money was charged.</p>
      {application && paid && (
        <>
          <Details rows={[
            ["Registration number", application.registration_no ?? who.applicant_id],
            ["Name", application.name],
            ["Amount", `₹${paid.amount_paise / 100}`],
            ["Transaction", paid.order_id],
            ["Paid on", paid.paid_at ? new Date(paid.paid_at).toLocaleString("en-IN") : "—"],
            ["Status", "Paid"],
          ]} />
          <p className="actions">
            <button onClick={() => window.print()}>Print or save as PDF</button>
          </p>
        </>
      )}
      {application && !paid && <p>No confirmed payment yet.</p>}
      <p><Link to="/dashboard">Back to my application</Link></p>
    </>
  );
}
