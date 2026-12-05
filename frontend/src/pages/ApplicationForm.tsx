import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { genders, latestBirthDate, qualifications, readForm, stepProblem, summary, type NewApplication } from "../applications";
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

export const STEPS = ["Personal details", "Contact and education", "Posts and exam districts", "Review and submit"];
const REVIEW = STEPS.length - 1;

/** One step at a time. Every step stays mounted, so nothing typed is lost on the way back and forth. */
export function ApplicationForm({
  email, busy, failure, onSubmit,
}: { email: string; busy: boolean; failure: string; onSubmit: (details: NewApplication) => void }) {
  const [step, setStep] = useState(0);
  const [review, setReview] = useState<NewApplication | null>(null);
  const [error, setError] = useState("");
  const [qualification, setQualification] = useState("");
  const { posts, failed } = usePosts();
  const [params] = useSearchParams();
  const first = params.get("post") ?? "";
  const wanted = posts.find((p) => p.code === first);
  const form = useRef<HTMLFormElement>(null);
  // Braces matter: some browsers return a promise from scrollTo, and React would call it as a clean-up.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [step]);
  const nameOfPost = (code: string) => {
    const post = posts.find((p) => p.code === code);
    return post ? postName(post) : code;
  };

  /** Moves on only when everything on this step is filled in correctly. */
  function next() {
    const section = form.current!.querySelector(`[data-step="${step}"]`)!;
    const fields = [...section.querySelectorAll<HTMLInputElement>("input, select, textarea")];
    if (!fields.every((field) => field.reportValidity())) return;
    const details = readForm(new FormData(form.current!));
    const problem = stepProblem(step, details);
    setError(problem);
    if (problem) return;
    if (step === REVIEW - 1) setReview(details);
    setStep(step + 1);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (step < REVIEW) return next();
    const details = readForm(new FormData(event.currentTarget));
    if (!details.declaration) return setError("Tick the declaration to submit.");
    setError("");
    onSubmit(details);
  }

  return (
    <>
      <ol className="progress" aria-label="Steps of the application">
        {STEPS.map((name, i) => (
          <li key={name} className={i === step ? "now" : i < step ? "done" : ""} aria-current={i === step ? "step" : undefined}>
            {name}
          </li>
        ))}
      </ol>

      {step === 0 && (
        <section className="hero">
          {wanted && <h2>Applying for: {postName(wanted)}</h2>}
          {wanted && (
            <p className="muted">
              {wanted.vacancies} vacancies · {qualifications[wanted.qualification]} or higher · {payRange(wanted)} ·{" "}
              <Link to="/posts">Choose a different post</Link>
            </p>
          )}
          <p>
            <strong>Keep ready:</strong> your name and date of birth as on your certificate, mobile number, address with PIN
            code, highest qualification, up to 5 posts and 3 exam districts. The fee is ₹500, paid after you submit.
          </p>
          <p className="muted">All fields are required unless marked optional.</p>
        </section>
      )}
      {wanted && qualification && !qualifies(qualification, wanted) && (
        <p className="alert" role="alert">
          Your qualification is not enough for {postName(wanted)}. Choose another post in step 3.
        </p>
      )}
      {failed && <p className="alert" role="alert">The list of posts could not be loaded. Reload the page.</p>}

      <form className="form" ref={form} onSubmit={submit} noValidate>
        <div data-step="0" hidden={step !== 0}>
          <fieldset>
            <legend>Personal details</legend>
            <label>Full name (as on your certificate)<input name="name" required maxLength={100} autoComplete="name" /></label>
            <label>Father's, mother's or guardian's name<input name="guardian_name" required maxLength={100} /></label>
            <label>
              Date of birth
              <input name="date_of_birth" type="date" required min="1950-01-01" max={latestBirthDate(new Date())} />
              <small>You must be at least 18.</small>
            </label>
            <label>Gender<select name="gender" required defaultValue=""><Options values={Object.entries(genders)} /></select></label>
          </fieldset>
        </div>

        <div data-step="1" hidden={step !== 1}>
          <fieldset>
            <legend>Contact and address</legend>
            <label>
              Email
              <input name="email" type="email" value={email} readOnly />
              <small>Your account's address. Messages about this application go here.</small>
            </label>
            <label>
              Mobile number
              <input name="mobile" type="tel" inputMode="numeric" required pattern="[6-9][0-9]{9}" maxLength={10} />
              <small>10 digits. Used for SMS and WhatsApp notices.</small>
            </label>
            <label>Address<textarea name="address" required minLength={5} maxLength={300} rows={3} /></label>
            <label>PIN code<input name="pincode" inputMode="numeric" required pattern="[1-9][0-9]{5}" maxLength={6} /></label>
            <label>Home district<select name="home_district" required defaultValue=""><Options values={districtOptions} /></select></label>
          </fieldset>
          <fieldset>
            <legend>Education</legend>
            <label>
              Highest qualification completed
              <select name="qualification" required value={qualification} onChange={(e) => setQualification(e.target.value)}><Options values={Object.entries(qualifications)} /></select>
            </label>
          </fieldset>
        </div>

        <div data-step="2" hidden={step !== 2}>
          <PostChoices posts={posts} qualification={qualification} first={first} />
          <fieldset>
            <legend>Exam centre districts</legend>
            <p className="muted">Choose three different districts, most preferred first.</p>
            {["First", "Second", "Third"].map((label, i) => (
              <label key={label}>
                {label} preference
                <select name={`preference${i + 1}`} required defaultValue=""><Options values={districtOptions} /></select>
              </label>
            ))}
          </fieldset>
          <fieldset>
            <legend>Accessibility needs (optional)</legend>
            <label className="check"><input type="checkbox" name="needs_wheelchair_access" />I need a wheelchair accessible room</label>
            <label className="check"><input type="checkbox" name="needs_scribe" />I need a scribe</label>
          </fieldset>
        </div>

        <div data-step="3" hidden={step !== REVIEW}>
          <p className="muted">Nothing has been sent yet. The details cannot be changed after you submit.</p>
          {review && <Details rows={summary(review, nameOfPost)} />}
          <label className="check">
            <input type="checkbox" name="declaration" />
            The details above are correct. I understand this is a demonstration and I have not entered real personal data.
          </label>
        </div>

        {(error || failure) && <p className="alert" role="alert">{error || failure}</p>}
        <div className="actions">
          {step > 0 && (
            <button type="button" className="secondary" onClick={() => { setError(""); setStep(step - 1); }}>Back</button>
          )}
          <button type="submit" disabled={busy}>{step === REVIEW ? "Submit application" : "Next"}</button>
        </div>
      </form>
    </>
  );
}
