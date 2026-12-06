import { useEffect, useState } from "react";
import type { Credentials } from "../applications";
import { downloadCard, loadCard, type MyCard } from "../cards";

const waiting: Record<string, string> = {
  AWAITING_PAYMENT: "Your fee confirmation is still reaching the seat allocation desk.",
  AWAITING_ALLOCATION: "Seats have not been allotted to you yet. The exam controller runs seat allocation after payments.",
  AWAITING_RELEASE: "Your seat is allotted. The controller has not released admit cards yet.",
  BEING_PREPARED: "Your card is in the queue and will appear here by itself.",
};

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
      {error && <p className="alert" role="alert">{error}</p>}
      {card?.status === "NOT_ISSUED" && (
        <p><span className="badge pending">Not issued yet</span> {waiting[card.stage ?? ""] ?? waiting.AWAITING_PAYMENT}</p>
      )}
      {card?.status === "ISSUED" && (
        <>
          <p>
            <strong>{card.district}</strong>, centre {card.centre_id}, shift {card.shift}, seat {card.seat_no}
            {card.version! > 1 && ` (replacement, version ${card.version})`}
          </p>
          <p>
            Exam on <strong>{card.exam_date}</strong>, starts {card.start_time}. Report by <strong>{card.reporting_time}</strong>.
          </p>
          <button onClick={() => downloadCard(who).catch((e: Error) => setError(e.message))}>
            Download admit card (PDF)
          </button>
        </>
      )}
    </>
  );
}
