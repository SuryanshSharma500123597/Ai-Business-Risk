import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { useHealth } from "../api/queries";
import { BrandMark } from "./BrandMark";
import { ErrorBoundary } from "./ErrorBoundary";
import "../design/identity.css";

export function Layout() {
  const { user, signOut } = useAuth();
  const health = useHealth();
  const location = useLocation();
  const h = health.data;
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="sidebar">
        <NavLink to="/" className="brand">
          <BrandMark />
          AI Business Risk
        </NavLink>
        <nav className="nav" aria-label="Main">
          <span className="nav-group" aria-hidden="true">
            Workspace
          </span>
          <NavLink to="/" end>
            Dashboard
          </NavLink>
          <NavLink to="/companies">
            Companies
          </NavLink>
          <NavLink to="/history">
            History
          </NavLink>
          <span className="nav-group" aria-hidden="true">
            Governance
          </span>
          <NavLink to="/audit">
            Audit
          </NavLink>
        </nav>
        <div className="userbox">
          {h && (
            <span className="meta" title={`API ${h.version}; database ${h.db ? "ok" : "down"}`}>
              LLM: {h.llm === "configured" ? "configured" : "not configured"}
            </span>
          )}
          <span className="meta">{user?.email}</span>
          <button type="button" className="btn small" onClick={signOut}>
            Sign out
          </button>
        </div>
      </header>
      <main className="content" id="main" tabIndex={-1}>
        <ErrorBoundary resetKey={location.pathname}>
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  );
}
