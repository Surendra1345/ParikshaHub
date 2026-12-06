import { Route, Routes } from "react-router-dom";
import { CandidatesOnly } from "./components/CandidatesOnly";
import { Layout } from "./components/Layout";
import { Allocation } from "./pages/Allocation";
import { Apply } from "./pages/Apply";
import { Dashboard } from "./pages/Dashboard";
import { Login } from "./pages/Login";
import { Pay } from "./pages/Pay";
import { Receipt } from "./pages/Receipt";
import { Results } from "./pages/Results";
import { Home } from "./pages/Home";
import { NotFound } from "./pages/NotFound";
import { Posts } from "./pages/Posts";
import { Staff } from "./pages/Staff";
import { RolePage } from "./pages/RolePage";
import { SystemStatus } from "./pages/SystemStatus";
import { Verify } from "./pages/Verify";

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="roles/:roleId" element={<RolePage />} />
        <Route path="apply" element={<CandidatesOnly><Apply /></CandidatesOnly>} />
        <Route path="allocation" element={<Allocation />} />
        <Route path="staff" element={<Staff />} />
        <Route path="login" element={<CandidatesOnly><Login /></CandidatesOnly>} />
        <Route path="dashboard" element={<CandidatesOnly><Dashboard /></CandidatesOnly>} />
        <Route path="pay/:orderId" element={<CandidatesOnly><Pay /></CandidatesOnly>} />
        <Route path="receipt" element={<Receipt />} />
        <Route path="result" element={<Results />} />
        <Route path="posts" element={<CandidatesOnly><Posts /></CandidatesOnly>} />
        <Route path="verify" element={<Verify />} />
        <Route path="status" element={<SystemStatus />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
