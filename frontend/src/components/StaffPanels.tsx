import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { postName, usePosts } from "../posts";
import { parseKey, QUESTIONS, staffRequest } from "../staff";
import { SheetImage } from "./SheetImage";
import { Applicants } from "./Applicants";

/** Loads a page of staff data and refreshes it every few seconds. */
function useStaffData<T>(session: string, path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const refresh = useCallback(
    () =>
      staffRequest<T>(session, path)
        .then((value) => { setData(value); setError(""); })
        .catch((e: Error) => setError(e.message)),
    [session, path],
  );
  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => clearInterval(timer);
  }, [refresh]);
  return { data, error, refresh };
}

/** Sends a form and says what happened. */
function useAction(session: string, after: () => void) {
  const [message, setMessage] = useState("");
  const send = (path: string, body: unknown, done: string) => {
    setMessage("Working…");
    staffRequest(session, path, body)
      .then(() => { setMessage(done); after(); })
      .catch((e: Error) => setMessage(e.message));
  };
  return { message, send };
}

const fields = (event: FormEvent<HTMLFormElement>) => {
  event.preventDefault();
  const data = new FormData(event.currentTarget);
  return (name: string) => String(data.get(name) ?? "").trim();
};

const Problem = ({ text }: { text: string }) => (text ? <p className="alert" role="alert">{text}</p> : null);
const Status = ({ text }: { text: string }) => (text ? <p role="status">{text}</p> : null);

function Table({ head, rows }: { head: string[]; rows: ReactNode[][] }) {
  return (
    <div className="table-scroll">
      <table>
        <thead><tr>{head.map((h) => <th scope="col" key={h}>{h}</th>)}</tr></thead>
        <tbody>
          {rows.map((row, i) => <tr key={i}>{row.map((cell, j) => <td key={j}>{cell}</td>)}</tr>)}
          {rows.length === 0 && <tr><td colSpan={head.length} className="muted">Nothing yet.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

interface Overview {
  sheets: Record<string, number>;
  keys: { version: number; reason: string; scored: number }[];
  revisions: { number: number; key_version: number; candidates: number; reason: string; release_at: string | null }[];
}

const keyRows = (o: Overview) => o.keys.map((k) => [k.version, k.reason, k.scored]);

interface Outstanding {
  count: number;
  outstanding: { barcode: string; batch_id: string; status: string; note: string | null }[];
  withdrawn: { barcode: string; reason: string; officer: string; note: string }[];
}

/** One missing or unreadable sheet blocks every key until someone decides what happened to it. */
function HeldSheets({ session }: { session: string }) {
  const { data, error, refresh } = useStaffData<Outstanding>(session, "/exam/outstanding");
  const { message, send } = useAction(session, refresh);

  function withdraw(event: FormEvent<HTMLFormElement>) {
    const value = fields(event);
    send(
      `/exam/sheets/${encodeURIComponent(value("barcode"))}/withdraw`,
      { reason: value("reason"), note: value("note") },
      "Left out of scoring.",
    );
  }

  function restore(event: FormEvent<HTMLFormElement>) {
    const value = fields(event);
    send(`/exam/sheets/${encodeURIComponent(value("barcode"))}/restore`, {}, "Restored.");
  }

  return (
    <>
      <h2>Sheets holding up scoring{data ? `: ${data.count}` : ""}</h2>
      <Problem text={error} />
      {data && <Table head={["Barcode", "Batch", "Status", "Note"]} rows={data.outstanding.map((s) => [s.barcode, s.batch_id, s.status, s.note ?? ""])} />}
      <h3>Leave a sheet out</h3>
      <form className="form" onSubmit={withdraw}>
        <label>Barcode<input name="barcode" required /></label>
        <label>
          Reason
          <select name="reason" required>
            <option value="ABSENT">Candidate was absent (nothing received)</option>
            <option value="LOST">Sheet is lost (nothing received)</option>
            <option value="UNREADABLE">Cannot be read or reviewed</option>
          </select>
        </label>
        <label>Note<input name="note" maxLength={300} /></label>
        <button type="submit">Leave out</button>
      </form>
      <h3>Left out</h3>
      {data && <Table head={["Barcode", "Reason", "Decided by", "Note"]} rows={data.withdrawn.map((s) => [s.barcode, s.reason, s.officer, s.note])} />}
      <form className="form" onSubmit={restore}>
        <label>Barcode to put back<input name="barcode" required /></label>
        <button type="submit" className="secondary">Put back</button>
      </form>
      <Status text={message} />
    </>
  );
}

interface Proof { revision: number; candidates: number; matches: boolean; first_difference: string | null }

/** Scenario 18: work the merit list out again from the sheets and the key, and compare. */
function MeritCheck({ session, revisions }: { session: string; revisions: number[] }) {
  const [number, setNumber] = useState("");
  const [text, setText] = useState("");
  const chosen = number || String(revisions.at(-1) ?? "");

  function run(path: "verify" | "rebuild") {
    setText("Working...");
    const request = path === "verify"
      ? staffRequest<Proof>(session, `/exam/revisions/${chosen}/verify`)
      : staffRequest<Proof>(session, `/exam/revisions/${chosen}/rebuild`, {});
    request
      .then((r) => setText(r.matches
        ? `Revision ${r.revision}: ${path === "verify" ? "recomputed" : "deleted and rebuilt"} from history and it matches the published list exactly (${r.candidates} candidates).`
        : `Revision ${r.revision} does not match: ${r.first_difference}.`))
      .catch((e: Error) => setText(e.message));
  }

  return (
    <>
      <h3>Check a merit list against history</h3>
      <div className="form">
        <label>
          Revision
          <select value={chosen} onChange={(e) => setNumber(e.target.value)}>
            {revisions.map((r) => <option key={r} value={r}>Revision {r}</option>)}
          </select>
        </label>
        <button type="button" disabled={!chosen} onClick={() => run("verify")}>Check against history</button>
        <button type="button" disabled={!chosen} onClick={() => run("rebuild")}>Delete and rebuild</button>
      </div>
      <Status text={text} />
      <Correction session={session} revisions={revisions} />
    </>
  );
}

/** Scenario 14: a published revision's normalisation was wrong; make the next revision. */
function Correction({ session, revisions }: { session: string; revisions: number[] }) {
  const [text, setText] = useState("");

  function correct(event: FormEvent<HTMLFormElement>) {
    const value = fields(event);
    const barcodes = value("barcodes").split(/[\s,]+/).filter(Boolean);
    setText("Working...");
    staffRequest<{ revision: number }>(session, `/exam/revisions/${encodeURIComponent(value("revision"))}/correct`, {
      leave_out: barcodes,
      reason: value("reason"),
    })
      .then((r) => setText(`Revision ${r.revision} made. Schedule its publication above; departments are told once it is visible.`))
      .catch((e: Error) => setText(e.message));
  }

  return (
    <>
      <h3>Correct a published normalisation</h3>
      <form className="form" onSubmit={correct}>
        <label>
          Revision to correct
          <select name="revision" defaultValue={revisions.at(-1)}>
            {revisions.map((r) => <option key={r} value={r}>Revision {r}</option>)}
          </select>
        </label>
        <label>
          Sheets that should not shape their shift's statistics
          <textarea name="barcodes" rows={2} required />
          <small>Barcodes separated by spaces. They are still ranked; only the shift's average and spread change.</small>
        </label>
        <label>Reason<input name="reason" minLength={3} maxLength={300} required /></label>
        <button type="submit">Make corrected revision</button>
      </form>
      <Status text={text} />
    </>
  );
}

export function Controller({ session }: { session: string }) {
  const { data, error, refresh } = useStaffData<Overview>(session, "/exam/overview");
  const notices = useStaffData<Record<string, number>>(session, "/notify/counts");
  const { message, send } = useAction(session, refresh);

  function publish(event: FormEvent<HTMLFormElement>) {
    const value = fields(event);
    send(
      `/exam/revisions/${encodeURIComponent(value("revision"))}/publish`,
      { release_at: new Date(value("release_at")).toISOString() },
      "Sent for publication. It becomes visible at the time you chose.",
    );
  }

  return (
    <>
      <p><Link to="/allocation" className="button">Seat allocation and admit cards</Link></p>
      <Applicants session={session} />
      <h2>Result revisions</h2>
      <Problem text={error} />
      {data && (
        <Table
          head={["Revision", "Key", "Candidates", "Reason", "Release time"]}
          rows={data.revisions.map((r) => [
            r.number, r.key_version, r.candidates, r.reason,
            r.release_at ? new Date(r.release_at).toLocaleString("en-IN") : "not scheduled",
          ])}
        />
      )}
      <h3>Schedule publication</h3>
      <form className="form" onSubmit={publish}>
        <label>
          Revision
          <select key={data?.revisions.length ?? 0} name="revision" required defaultValue={data?.revisions.at(-1)?.number}>
            {data?.revisions.map((r) => (
              <option key={r.number} value={r.number}>Revision {r.number}: {r.reason}</option>
            ))}
            {!data?.revisions.length && <option value="">No revision yet. Publish a key first.</option>}
          </select>
        </label>
        <label>Visible from<input name="release_at" type="datetime-local" required /></label>
        <button type="submit">Publish</button>
      </form>
      <Status text={message} />
      <MeritCheck session={session} revisions={data?.revisions.map((r) => r.number) ?? []} />
      <HeldSheets session={session} />
      <h2>Notifications</h2>
      <Problem text={notices.error} />
      {notices.data && (
        <Table
          head={["Channel", "Status", "Messages"]}
          rows={Object.entries(notices.data).map(([key, total]) => {
            const [channel, status] = key.split(".");
            return [channel, status, String(total)];
          })}
        />
      )}
    </>
  );
}

export function Expert({ session }: { session: string }) {
  const { data, error, refresh } = useStaffData<Overview>(session, "/exam/overview");
  const { message, send } = useAction(session, refresh);

  const [typed, setTyped] = useState("");
  const [short, setShort] = useState("");
  const count = parseKey(typed).length;

  function publish(event: FormEvent<HTMLFormElement>) {
    const value = fields(event);
    if (count !== QUESTIONS) {
      setShort(`${count} answers typed; ${QUESTIONS} are needed.`);
      return;
    }
    setShort("");
    const by_shift: Record<number, string[]> = {};
    for (const shift of [1, 2, 3]) {
      const own = parseKey(value(`shift${shift}`));
      if (own.length > 0) by_shift[shift] = own;
    }
    send(
      "/exam/keys",
      { answers: parseKey(value("answers")), reason: value("reason"), by_shift: Object.keys(by_shift).length ? by_shift : undefined },
      "Key accepted. Scoring has started.",
    );
  }

  return (
    <>
      <Problem text={error} />
      <h2>Published keys</h2>
      {data && <Table head={["Version", "Reason", "Sheets scored"]} rows={keyRows(data)} />}
      <h2>Publish a key</h2>
      <form className="form" onSubmit={publish}>
        <label>
          {QUESTIONS} answers
          <textarea name="answers" rows={6} required value={typed} onChange={(e) => setTyped(e.target.value)} />
          <small>
            In question order, separated by spaces. A or AC for accepted options, X for a dropped question.{" "}
            <strong>{count} of {QUESTIONS} typed.</strong>
          </small>
        </label>
        <details>
          <summary>A different paper for a shift? Add its own key (optional)</summary>
          {[1, 2, 3].map((shift) => (
            <label key={shift}>
              Shift {shift} key
              <textarea name={`shift${shift}`} rows={3} />
              <small>Leave empty to use the answers above for shift {shift}.</small>
            </label>
          ))}
        </details>
        <label>Reason<input name="reason" minLength={3} maxLength={300} required /></label>
        <button type="submit">Publish key and score</button>
      </form>
      <Problem text={short} />
      <Status text={message} />
    </>
  );
}

interface Waiting { barcode: string; batch_id: string; answers: string | null; note: string | null }

export function Scanning({ session }: { session: string }) {
  const overview = useStaffData<Overview>(session, "/exam/overview");
  const { data, error, refresh } = useStaffData<{ review: Waiting[]; rescan: Waiting[] }>(session, "/exam/attention");
  const { message, send } = useAction(session, refresh);
  const [open, setOpen] = useState<{ barcode: string; answers: string | null } | null>(null);
  const [typed, setTyped] = useState({ barcode: "", answers: "" });

  const sheetBox = useRef<HTMLDivElement>(null);

  function show(barcode: string, answers: string | null) {
    setOpen({ barcode, answers });
    setTyped({ barcode, answers: answers ?? "" });
    if (answers === null) {
      // Looked up by barcode: ask what was read, so the table and the review box can be filled in.
      staffRequest<{ answers: string | null }>(session, `/exam/sheets/${encodeURIComponent(barcode)}`)
        .then((found) => {
          setOpen((now) => (now?.barcode === barcode ? { barcode, answers: found.answers } : now));
          setTyped((now) => (now.barcode === barcode ? { barcode, answers: found.answers ?? "" } : now));
        })
        .catch(() => {});
    }
    // The sheet is lower on the page than the button that opens it.
    setTimeout(() => sheetBox.current?.scrollIntoView?.({ behavior: "smooth", block: "start" }), 50);
  }

  function review(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    send(`/exam/sheets/${encodeURIComponent(typed.barcode.trim())}/review`, { answers: typed.answers.trim().toUpperCase() }, "Review saved.");
  }

  const view = (sheet: Waiting) => (
    <button type="button" className="secondary" onClick={() => show(sheet.barcode, sheet.answers)}>View sheet</button>
  );

  return (
    <>
      <Problem text={error || overview.error} />
      <h2>Sheets by status</h2>
      {overview.data && <Table head={["Status", "Sheets"]} rows={Object.entries(overview.data.sheets)} />}
      <h2>Waiting for review</h2>
      {data && <Table head={["Barcode", "Batch", "Note", "Image"]} rows={data.review.map((s) => [s.barcode, s.batch_id, s.note ?? "", view(s)])} />}
      <h2>Damaged: scan again</h2>
      {data && <Table head={["Barcode", "Batch", "Note"]} rows={data.rescan.map((s) => [s.barcode, s.batch_id, s.note ?? ""])} />}
      <h2>Look at any sheet</h2>
      <form
        className="form"
        onSubmit={(event) => {
          const barcode = fields(event)("barcode");
          show(barcode, null);
        }}
      >
        <label>Barcode<input name="barcode" required /></label>
        <button type="submit" className="secondary">View sheet</button>
      </form>
      <div ref={sheetBox}>
        {open && <SheetImage session={session} barcode={open.barcode} readAs={open.answers} />}
      </div>
      <h2>Record a review</h2>
      <form className="form" onSubmit={review}>
        <label>Barcode<input value={typed.barcode} onChange={(e) => setTyped({ ...typed, barcode: e.target.value })} required /></label>
        <label>
          Answers
          <textarea rows={3} value={typed.answers} onChange={(e) => setTyped({ ...typed, answers: e.target.value })} minLength={QUESTIONS} maxLength={QUESTIONS} required />
          <small>{QUESTIONS} characters: A–D, - for blank, * for more than one mark. “View sheet” fills in what was read; correct the doubtful ones.</small>
        </label>
        <p className="muted">The review is recorded under your sign-in.</p>
        <button type="submit">Save review</button>
      </form>
      <Status text={message} />
    </>
  );
}

interface Money {
  payments: { status: string; count: number; rupees: number }[];
  refunds: { status: string; count: number; rupees: number }[];
  oldest_unsettled: { order_id: string; status: string; created_at: string; checks: number }[];
}

export function Finance({ session }: { session: string }) {
  const { data, error } = useStaffData<Money>(session, "/registration/finance/summary");
  const rows = (list: Money["payments"]) => list.map((p) => [p.status, p.count, `₹${p.rupees.toLocaleString("en-IN")}`]);
  return (
    <>
      <Problem text={error} />
      {data && (
        <>
          <h2>Fee payments</h2>
          <Table head={["Status", "Orders", "Amount"]} rows={rows(data.payments)} />
          <h2>Refunds</h2>
          <Table head={["Status", "Refunds", "Amount"]} rows={rows(data.refunds)} />
          <h2>Not yet settled by the gateway</h2>
          <Table
            head={["Order", "Status", "Since", "Checks"]}
            rows={data.oldest_unsettled.map((p) => [p.order_id, p.status, new Date(p.created_at).toLocaleString("en-IN"), p.checks])}
          />
        </>
      )}
    </>
  );
}

interface Selections {
  department: string;
  published: boolean;
  revision?: number;
  reason?: string;
  selected: { applicant_id: string; rank: number; post: string; normalised: string }[];
}

export function Department({ session }: { session: string }) {
  const { data, error } = useStaffData<Selections>(session, "/results/selections");
  const { posts } = usePosts();
  const title = (code: string) => {
    const post = posts.find((p) => p.code === code);
    return post ? postName(post) : code;
  };
  return (
    <>
      <Problem text={error} />
      {data && !data.published && <p>No results have been published yet.</p>}
      {data?.published && (
        <>
          <h2>{data.department}: selection list, revision {data.revision}</h2>
          <p className="muted">{data.reason}</p>
          <Table
            head={["Rank", "Applicant ID", "Post", "Normalised marks"]}
            rows={data.selected.map((s) => [s.rank, s.applicant_id, title(s.post), s.normalised])}
          />
        </>
      )}
    </>
  );
}
