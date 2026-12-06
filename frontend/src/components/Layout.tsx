import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { savedAccount } from "../account";
import { savedSignIn } from "../staff";

export function Layout() {
  useLocation(); // the menu is read again after signing in or out
  const signedIn = savedAccount() !== null;
  // Staff run the examination; posts and applying are for candidates only.
  const staff = savedSignIn() !== null;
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
            {!staff && (
              <>
                <NavLink to="/posts">Posts</NavLink>
                {signedIn ? <NavLink to="/dashboard">My account</NavLink> : <NavLink to="/login">Sign in</NavLink>}
                <NavLink to="/result">Result</NavLink>
              </>
            )}
            <NavLink to="/staff">{staff ? "Staff desk" : "Staff sign-in"}</NavLink>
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
