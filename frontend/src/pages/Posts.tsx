import { useState } from "react";
import { Link } from "react-router-dom";
import { qualifications } from "../applications";
import { ExamInfo } from "../components/ExamInfo";
import { applyFor, payRange, qualifies, usePosts } from "../posts";

export function Posts() {
  const { posts, failed } = usePosts();
  const [search, setSearch] = useState("");
  const [qualification, setQualification] = useState("");
  const shown = posts.filter(
    (p) =>
      `${p.title} ${p.department}`.toLowerCase().includes(search.trim().toLowerCase()) &&
      (!qualification || qualifies(qualification, p)),
  );

  return (
    <>
      <h1>Posts you can apply for</h1>
      <ExamInfo />
      <p><Link className="button" to="/apply">Apply now</Link></p>
      {failed && <p className="alert" role="alert">The list of posts could not be loaded. Please try again.</p>}
      <div className="form filters">
        <label>Search by role or department<input value={search} onChange={(e) => setSearch(e.target.value)} /></label>
        <label>
          Show posts open to my qualification
          <select value={qualification} onChange={(e) => setQualification(e.target.value)}>
            <option value="">Any</option>
            {Object.entries(qualifications).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
      </div>
      <p className="muted" aria-live="polite">
        {shown.length} posts, {shown.reduce((sum, p) => sum + p.vacancies, 0).toLocaleString("en-IN")} vacancies.
        Departments, duties and pay are made up for this demonstration.
      </p>
      <p className="muted">Select a post to apply for it.</p>
      <div className="cards">
        {shown.map((p) => (
          <Link key={p.code} to={applyFor(p.code)} className="card">
            <h3>{p.title}</h3>
            <p><strong>{p.department}</strong></p>
            <p>{p.description}</p>
            <p className="muted">
              {p.vacancies} vacancies · {qualifications[p.qualification]} or higher<br />{payRange(p)}
            </p>
            <p className="card-action">Apply for this post →</p>
          </Link>
        ))}
      </div>
    </>
  );
}
