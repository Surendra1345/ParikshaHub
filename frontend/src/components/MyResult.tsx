import { useEffect, useState } from "react";
import type { Credentials } from "../applications";
import { questionRows } from "../results";

export interface Result {
  published: boolean;
  revision: number;
  reason: string;
  result: {
    normalised: string; rank: number; raw: string | number; correct: number; wrong: number; blank: number;
    dropped: number; shift: number; post: string | null; key_version: number; fingerprint?: string; answers?: string; accepted?: string; changes: { question: number; your_answer: string; old_key: string; new_key: string; change: number }[];
  };
  earlier_revisions: { revision: number; normalised: string; rank: number }[];
}

export function MyResult({ who, nameOfPost }: { who: Credentials; nameOfPost: (code: string) => string }) {
  const [data, setData] = useState<Result | null>(null);

  useEffect(() => {
    const check = () =>
      fetch(`/api/results/results/${who.applicant_id}`, { headers: { "x-applicant-token": who.token } })
        .then((response) => (response.ok ? response.json() : null))
        .then(setData)
        .catch(() => setData(null));
    check();
    const timer = setInterval(check, 10000);
    return () => clearInterval(timer);
  }, [who]);

  return <ResultView data={data} nameOfPost={nameOfPost} />;
}

export function ResultView({ data, nameOfPost }: { data: Result | null; nameOfPost: (code: string) => string }) {
  return (
    <>
      {!data?.published && <p><span className="badge pending">Not published</span></p>}
      {data?.published && (
        <>
          <p>
            <strong>{data.result.normalised}</strong> normalised marks · rank <strong>{data.result.rank}</strong> ·{" "}
            {data.result.post ? `selected for ${nameOfPost(data.result.post)}` : "not selected"}
          </p>
          <p>
            Revision {data.revision}: {data.reason}. Shift {data.result.shift}: {data.result.correct} correct,{" "}
            {data.result.wrong} wrong, {data.result.blank} blank, answer key {data.result.key_version}.
          </p>
          {data.result.fingerprint && (
            <p><small>Result fingerprint: <code>{data.result.fingerprint}</code> (it changes if the sheet, key, marks or rank change)</small></p>
          )}
          {data.result.changes.map((c) => (
            <p key={c.question}>
              Question {c.question}: you marked {c.your_answer}; accepted answer changed from {c.old_key} to {c.new_key}
              {" "}({c.change > 0 ? "+" : ""}{c.change} marks).
            </p>
          ))}
          {data.result.answers && data.result.accepted && (
            <Answers answers={data.result.answers} accepted={data.result.accepted} raw={data.result.raw} />
          )}
          {data.earlier_revisions.map((r) => (
            <p className="muted" key={r.revision}>Earlier revision {r.revision}: {r.normalised} marks, rank {r.rank}</p>
          ))}
        </>
      )}
    </>
  );
}

function Answers({ answers, accepted, raw }: { answers: string; accepted: string; raw: string | number }) {
  return (
    <details>
      <summary>Your answers, question by question (raw marks {raw})</summary>
      <div className="table-scroll">
        <table>
          <thead>
            <tr><th scope="col">Question</th><th scope="col">Read from your sheet</th><th scope="col">Accepted answer</th><th scope="col">Marks</th></tr>
          </thead>
          <tbody>
            {questionRows(answers, accepted).map((row) => (
              <tr key={row.question}>
                <td>{row.question}</td>
                <td>{row.yours}</td>
                <td>{row.accepted}</td>
                <td><span className={`badge ${row.marks > 0 ? "ready" : row.marks < 0 ? "unavailable" : "pending"}`}>{row.marks > 0 ? "+1" : row.marks}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
