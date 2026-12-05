import { Link, NavLink, Outlet } from "react-router-dom";

export function Layout() {
  return (
    <>
      <a className="skip" href="#content">Skip to content</a>
      <div className="notice">Demonstration system for a fictional board. Do not enter real personal data.</div>
      <header>
        <div className="wrap header-row">
          <Link to="/" className="brand">
            <span className="mark" aria-hidden="true">PH</span>
            <span>
              <strong>ParikshaHub</strong>
              <small>Saptagiri State Recruitment Board</small>
            </span>
          </Link>
          <nav aria-label="Main">
            <NavLink to="/" end>Home</NavLink>
            <NavLink to="/roles/candidate">Candidate</NavLink>
            <NavLink to="/dashboard">My application</NavLink>
            <NavLink to="/result">Result</NavLink>
            <NavLink to="/staff">Staff sign-in</NavLink>
            <NavLink to="/status">System status</NavLink>
          </nav>
        </div>
      </header>
      <main id="content" className="wrap">
        <Outlet />
      </main>
      <footer>
        <div className="wrap">ParikshaHub take-home project. Not an official government website.</div>
      </footer>
    </>
  );
}
