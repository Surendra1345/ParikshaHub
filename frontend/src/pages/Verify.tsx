import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { CardCheck } from "../cards";

/** Where an admit card's QR code leads. */
export function Verify() {
  const [params] = useSearchParams();
  const query = params.toString();
  const [result, setResult] = useState<CardCheck | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    fetch(`/api/allocation/cards/verify?${query}`)
      .then((response) => (response.ok ? response.json() : Promise.reject(response.status)))
      .then(setResult)
      .catch(() => setFailed(true));
  }, [query]);

  return (
    <>
      <h1>Admit card check</h1>
      {failed && <p className="alert" role="alert">The card could not be checked. Do not treat it as valid.</p>}
      {result && (
        <>
          <p><span className={`badge ${result.valid ? "ready" : "unavailable"}`}>{result.valid ? "Valid card" : "Not valid"}</span></p>
          <p>
            {result.valid
              ? `Centre ${result.centre_id}, shift ${result.shift}, seat ${result.seat_no}. ${result.exam_date}, report by ${result.reporting_time}, starts ${result.start_time}.`
              : `Reason: ${result.reason}.`}
          </p>
        </>
      )}
    </>
  );
}
