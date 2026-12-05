import { Link } from "react-router-dom";
import { roles } from "../roles";

const steps = ["Apply", "Pay", "Seat", "Admit card", "Exam", "Scoring", "Objections", "Result"];

export function Home() {
  return (
    <>
      <section className="hero">
        <h1>One written exam, from application to selection</h1>
        <p>Fees, seat allocation, admit cards, answer sheet scoring and results in one place.</p>
        <p><Link className="button" to="/posts">See posts and apply</Link></p>
      </section>

      <h2>Exam stages</h2>
      <ol className="steps">
        {steps.map((step) => <li key={step}>{step}</li>)}
      </ol>

      <h2>Choose your role</h2>
      <p className="muted">Sign-in is not built yet. These pages show what each role will be able to do.</p>
      <div className="cards">
        {roles.map((role) => (
          <Link key={role.id} to={`/roles/${role.id}`} className="card">
            <h3>{role.name}</h3>
            <p>{role.summary}</p>
          </Link>
        ))}
      </div>
    </>
  );
}
