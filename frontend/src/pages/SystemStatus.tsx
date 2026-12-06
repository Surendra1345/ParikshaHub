import { useCallback, useEffect, useState } from "react";
import { fetchStatus, type SystemState } from "../api";

const REFRESH_MS = 5000;

export function SystemStatus() {
  const [state, setState] = useState<SystemState | null>(null);
  const [failed, setFailed] = useState(false);
  const [checkedAt, setCheckedAt] = useState<Date | null>(null);

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const next = await fetchStatus(signal ?? AbortSignal.timeout(4000));
      setState(next);
      setFailed(false);
    } catch {
      if (signal?.aborted) return;
      // Old results are cleared so a dead gateway never looks healthy.
      setState(null);
      setFailed(true);
    }
    setCheckedAt(new Date());
  }, []);

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), REFRESH_MS);
    return () => clearInterval(timer);
  }, [load]);

  return (
    <>
      <h1>System status</h1>
      <p className="muted" aria-live="polite">
        {checkedAt ? `Last checked ${checkedAt.toLocaleTimeString()}. Refreshes every 5 seconds.` : "Checking…"}
      </p>
      {failed && <p className="alert" role="alert">The gateway cannot be reached.</p>}
      {state && (
        <div className="table-scroll">
          <table>
            <thead>
              <tr><th scope="col">Service</th><th scope="col">State</th></tr>
            </thead>
            <tbody>
              {Object.entries(state).map(([name, value]) => (
                <tr key={name}>
                  <td className="capital">{name}</td>
                  <td>
                    <span className={`badge ${value}`}>{value === "ready" ? "✓ Ready" : "✕ Unavailable"}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <button type="button" onClick={() => void load()}>Check now</button>
    </>
  );
}
