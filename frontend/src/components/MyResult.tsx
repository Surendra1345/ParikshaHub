import { useEffect, useState } from "react";
import type { Credentials } from "../applications";

export interface Result {
  published: boolean;
  revision: number;
  reason: string;
  result: {
    normalised: string; rank: number; raw: string | number; correct: number; wrong: number; blank: number;
    dropped: number; shift: number; post: string | null; key_version: number; changes: { question: number; your_answer: string; old_key: string; new_key: string; change: number }[];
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
          {data.result.changes.map((c) => (
            <p key={c.question}>
              Question {c.question}: you marked {c.your_answer}; accepted answer changed from {c.old_key} to {c.new_key}
              {" "}({c.change > 0 ? "+" : ""}{c.change} marks).
            </p>
          ))}
          {data.earlier_revisions.map((r) => (
            <p className="muted" key={r.revision}>Earlier revision {r.revision}: {r.normalised} marks, rank {r.rank}</p>
          ))}
        </>
      )}
    </>
  );
}
