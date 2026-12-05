import { useCallback, useEffect, useState, type FormEvent } from "react";
import { loadApplicants } from "../applicants";
import { postName, usePosts } from "../posts";

type Loaded = Awaited<ReturnType<typeof loadApplicants>>;

/** Who applied, who paid, who has a seat and a card, and who has been told. */
export function Applicants({ session }: { session: string }) {
  const [filter, setFilter] = useState({ search: "", fee: "all", page: 1 });
  const [data, setData] = useState<Loaded | null>(null);
  const [error, setError] = useState("");
  const { posts } = usePosts();

  const refresh = useCallback(
    () =>
      loadApplicants(session, filter.search, filter.fee, filter.page)
        .then((loaded) => { setData(loaded); setError(""); })
        .catch((e: Error) => setError(e.message)),
    [session, filter],
  );
  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => clearInterval(timer);
  }, [refresh]);

  function find(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    setFilter({ search: String(values.get("search")), fee: String(values.get("fee")), page: 1 });
  }

  const nameOfPost = (code: string | null) => {
    const post = posts.find((p) => p.code === code);
    return post ? postName(post) : (code ?? "—");
  };
  const pages = data ? Math.max(1, Math.ceil(data.list.matching / data.list.page_size)) : 1;

  return (
    <>
      <h2>Applicants</h2>
      {data && (
        <p>
          <strong>{data.list.total.toLocaleString("en-IN")}</strong> applied ·{" "}
          <strong>{data.list.paid.toLocaleString("en-IN")}</strong> paid ·{" "}
          <strong>{(data.list.total - data.list.paid).toLocaleString("en-IN")}</strong> not paid
        </p>
      )}
      <form className="form filters" onSubmit={find}>
        <label>Name, email or registration number<input name="search" maxLength={100} /></label>
        <label>
          Fee
          <select name="fee">
            <option value="all">All</option>
            <option value="paid">Paid</option>
            <option value="unpaid">Not paid</option>
          </select>
        </label>
        <button type="submit">Search</button>
      </form>
      {error && <p className="alert" role="alert">{error}</p>}
      {data?.incomplete && <p className="alert" role="status">Seat or message details could not be loaded just now.</p>}
      {data && (
        <>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">Applicant</th><th scope="col">First post</th><th scope="col">Fee</th>
                  <th scope="col">Seat</th><th scope="col">Admit card</th><th scope="col">Card message</th>
                </tr>
              </thead>
              <tbody>
                {data.rows.map(({ applicant, seat, card, notice }) => (
                  <tr key={applicant.applicant_id}>
                    <td><strong>{applicant.name}</strong><br /><span className="muted">{applicant.registration_no ?? "—"} · {applicant.email}</span></td>
                    <td>{nameOfPost(applicant.first_post)}</td>
                    <td><span className={`badge ${applicant.paid ? "ready" : "unavailable"}`}>{applicant.paid ? "Paid" : "Not paid"}</span></td>
                    <td>{seat}</td>
                    <td>{card}</td>
                    <td>{notice}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="actions">
            <button type="button" className="secondary" disabled={filter.page <= 1} onClick={() => setFilter({ ...filter, page: filter.page - 1 })}>Previous</button>
            <span>Page {filter.page} of {pages}</span>
            <button type="button" className="secondary" disabled={filter.page >= pages} onClick={() => setFilter({ ...filter, page: filter.page + 1 })}>Next</button>
          </div>
        </>
      )}
    </>
  );
}
