import { useEffect, useState } from "react";
import { loadSheet, OPTIONS } from "../sheet";

const COLUMN = 25;

/** The scanned sheet, drawn from the received file, beside what was read from it. */
export function SheetImage({ session, barcode, readAs }: { session: string; barcode: string; readAs: string | null }) {
  const [cells, setCells] = useState<number[][] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setCells(null);
    setError("");
    loadSheet(session, barcode).then(setCells).catch((e: Error) => setError(e.message));
  }, [session, barcode]);

  if (error) return <p className="alert" role="alert">{error}</p>;
  if (!cells) return <p className="muted">Loading the sheet…</p>;
  const starts = Array.from({ length: Math.ceil(cells.length / COLUMN) }, (_, i) => i * COLUMN);
  return (
    <figure className="sheet">
      <figcaption>
        Sheet <strong>{barcode}</strong> as received. Dark is a filled mark; grey is a faint one for you to judge.
        The letter after each row is what the machine read.
      </figcaption>
      <div className="sheet-columns">
        {starts.map((start) => (
          <table key={start}>
            <thead>
              <tr><th scope="col">Q</th>{OPTIONS.map((o) => <th scope="col" key={o}>{o}</th>)}<th scope="col">Read</th></tr>
            </thead>
            <tbody>
              {cells.slice(start, start + COLUMN).map((row, i) => (
                <tr key={i}>
                  <th scope="row">{start + i + 1}</th>
                  {row.map((shade, o) => (
                    <td key={o}>
                      <span
                        className="bubble"
                        style={{ background: `rgb(${shade},${shade},${shade})` }}
                        title={`Question ${start + i + 1}, ${OPTIONS[o]}: brightness ${shade}`}
                      />
                    </td>
                  ))}
                  <td>{readAs?.[start + i] ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ))}
      </div>
    </figure>
  );
}
