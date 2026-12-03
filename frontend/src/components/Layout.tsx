import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { useHealth } from "../api/queries";
import { ErrorBoundary } from "./ErrorBoundary";

export function Layout() {
  const { user, signOut } = useAuth();
  const health = useHealth();
  const location = useLocation();
  const h = health.data;
  return (
    <div className="app-shell">
      <header className="topbar">
        <NavLink to="/" className="brand">
          AI <span>Business Risk</span>
        </NavLink>
        <nav className="nav" aria-label="Main">
          <NavLink to="/" end>
            Dashboard
          </NavLink>
          <NavLink to="/companies">Companies</NavLink>
          <NavLink to="/audit">Audit</NavLink>
        </nav>
        <div className="userbox">
          {h && (
            <span title={`API ${h.version}; database ${h.db ? "ok" : "down"}`}>
              LLM: {h.llm === "configured" ? "configured" : "not configured"}
            </span>
          )}
          <span>{user?.email}</span>
          <button type="button" className="btn small" onClick={signOut}>
            Sign out
          </button>
        </div>
      </header>
      <main className="content">
        <ErrorBoundary resetKey={location.pathname}>
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  );
}
