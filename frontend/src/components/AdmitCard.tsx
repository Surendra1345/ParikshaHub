import { useEffect, useState } from "react";
import type { Credentials } from "../applications";
import { downloadCard, loadCard, type MyCard } from "../cards";

export function AdmitCard({ who }: { who: Credentials }) {
  const [card, setCard] = useState<MyCard | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const check = () => loadCard(who).then((c) => { setCard(c); setError(""); }).catch((e: Error) => setError(e.message));
    check();
    const timer = setInterval(check, 5000);
    return () => clearInterval(timer);
  }, [who]);

  return (
    <>
      <h3>Admit card</h3>
      {error && <p className="alert" role="alert">{error}</p>}
      {card?.status === "NOT_ISSUED" && <p><span className="badge pending">Not issued yet</span></p>}
      {card?.status === "ISSUED" && (
        <>
          <p>
            <strong>{card.district}</strong>, centre {card.centre_id}, shift {card.shift}, seat {card.seat_no}
            {card.version! > 1 && ` (replacement, version ${card.version})`}
          </p>
          <button onClick={() => downloadCard(who).catch((e: Error) => setError(e.message))}>
            Download admit card (PDF)
          </button>
        </>
      )}
    </>
  );
}
