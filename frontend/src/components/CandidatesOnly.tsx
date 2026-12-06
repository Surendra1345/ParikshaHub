import type { ReactNode } from "react";
import { Navigate } from "react-router-dom";
import { savedSignIn } from "../staff";

/** Pages for candidates. A signed-in staff member is sent to their own desk instead. */
export function CandidatesOnly({ children }: { children: ReactNode }) {
  return savedSignIn() ? <Navigate to="/staff" replace /> : children;
}
