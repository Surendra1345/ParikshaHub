import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { genders, latestBirthDate, qualifications, readForm, summary, type NewApplication } from "../applications";
import { ExamInfo } from "../components/ExamInfo";
import { PostChoices } from "../components/PostChoices";
import { districts } from "../districts";
import { payRange, postName, qualifies, usePosts } from "../posts";

function Options({ values }: { values: [string, string][] }) {
  return (
    <>
      <option value="" disabled>Select</option>
      {values.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
    </>
  );
}

const districtOptions = districts.map((d): [string, string] => [d, d]);

export function Details({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="details">
      {rows.map(([label, value]) => (
        <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
      ))}
    </dl>
  );
}

/** Fill in, review, then submit. The form stays mounted during review so nothing typed is lost. */
export function ApplicationForm({ busy, onSubmit }: { busy: boolean; onSubmit: (details: NewApplication) => void }) {
  const [review, setReview] = useState<NewApplication | null>(null);
  const [error, setError] = useState("");
  const [qualification, setQualification] = useState("");
  const { posts, failed } = usePosts();
  const [params] = useSearchParams();
  const first = params.get("post") ?? "";
  const wanted = posts.find((p) => p.code === first);
  useEffect(() => window.scrollTo(0, 0), []);
  const nameOfPost = (code: string) => {
    const post = posts.find((p) => p.code === code);
    return post ? postName(post) : code;
  };

  function check(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const details = readForm(new FormData(event.currentTarget));
    if (new Set(details.district_preferences).size !== 3) {
      setError("Choose three different exam districts.");
      return;
    }
    setError("");
    setReview(details);
    window.scrollTo(0, 0);
  }

  return (
    <>
      {!review && wanted && (
        <section className="hero">
          <h2>Applying for: {postName(wanted)}</h2>
          <p>{wanted.description}</p>
          <p className="muted">
            {wanted.vacancies} vacancies · {qualifications[wanted.qualification]} or higher · {payRange(wanted)}
          </p>
          <p><Link to="/posts">Choose a different post</Link></p>
        </section>
      )}
      {!review && wanted && qualification && !qualifies(qualification, wanted) && (
        <p className="alert" role="alert">
          Your qualification is not enough for this post. Choose another one under “Posts you are applying for”.
        </p>
      )}
      {!review && <ExamInfo />}
      {failed && <p className="alert" role="alert">The list of posts could not be loaded. Reload the page.</p>}
      <form className="form" onSubmit={check} hidden={review !== null}>
        <p className="muted">All fields are required unless marked optional.</p>

        <fieldset>
          <legend>1. Personal details</legend>
          <label>Full name (as on your certificate)<input name="name" required maxLength={100} /></label>
          <label>Father's, mother's or guardian's name<input name="guardian_name" required maxLength={100} /></label>
          <label>
            Date of birth
            <input name="date_of_birth" type="date" required min="1950-01-01" max={latestBirthDate(new Date())} />
            <small>You must be at least 18.</small>
          </label>
          <label>Gender<select name="gender" required defaultValue=""><Options values={Object.entries(genders)} /></select></label>
        </fieldset>

        <fieldset>
          <legend>2. Contact and address</legend>
          <label>
            Mobile number
            <input name="mobile" type="tel" inputMode="numeric" required pattern="[6-9][0-9]{9}" maxLength={10} />
            <small>10 digits. Used for exam notifications.</small>
          </label>
          <label>Email<input name="email" type="email" required maxLength={200} /></label>
          <label>Address<textarea name="address" required minLength={5} maxLength={300} rows={3} /></label>
          <label>PIN code<input name="pincode" inputMode="numeric" required pattern="[1-9][0-9]{5}" maxLength={6} /></label>
          <label>Home district<select name="home_district" required defaultValue=""><Options values={districtOptions} /></select></label>
        </fieldset>

        <fieldset>
          <legend>3. Education</legend>
          <label>
            Highest qualification completed
            <select name="qualification" required value={qualification} onChange={(e) => setQualification(e.target.value)}><Options values={Object.entries(qualifications)} /></select>
          </label>
        </fieldset>

        <PostChoices posts={posts} qualification={qualification} first={first} />

        <fieldset>
          <legend>5. Exam centre preferences</legend>
          <p className="muted">Choose three different districts, most preferred first.</p>
          {["First", "Second", "Third"].map((label, i) => (
            <label key={label}>
              {label} preference
              <select name={`preference${i + 1}`} required defaultValue=""><Options values={districtOptions} /></select>
            </label>
          ))}
        </fieldset>

        <fieldset>
          <legend>6. Accessibility needs (optional)</legend>
          <label className="check"><input type="checkbox" name="needs_wheelchair_access" />I need a wheelchair accessible room</label>
          <label className="check"><input type="checkbox" name="needs_scribe" />I need a scribe</label>
        </fieldset>

        <fieldset>
          <legend>7. Declaration</legend>
          <label className="check">
            <input type="checkbox" name="declaration" required />
            The details above are correct. I understand this is a demonstration and I have not entered real personal data.
          </label>
        </fieldset>

        {error && <p className="alert" role="alert">{error}</p>}
        <button type="submit">Review application</button>
      </form>

      {review && (
        <section className="panel">
          <h2>Check your details</h2>
          <p className="muted">Nothing has been sent yet. The details cannot be changed after you submit.</p>
          <Details rows={summary(review, nameOfPost)} />
          <div className="actions">
            <button className="secondary" onClick={() => setReview(null)}>Edit details</button>
            <button disabled={busy} onClick={() => onSubmit(review)}>Continue to verification</button>
          </div>
        </section>
      )}
    </>
  );
}
