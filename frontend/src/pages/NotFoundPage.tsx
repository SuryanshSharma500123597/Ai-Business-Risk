import { Link, useLocation } from "react-router-dom";
import { EmptyState, PageHead } from "../components/ui";

export function NotFoundPage() {
  const { pathname } = useLocation();
  return (
    <>
      <PageHead title="Page not found" />
      <div className="card">
        <EmptyState title="There is nothing at this address">
          <code>{pathname}</code>
          <div className="row" style={{ justifyContent: "center", marginTop: "0.75rem" }}>
            <Link className="btn primary" to="/">
              Go to dashboard
            </Link>
            <Link className="btn" to="/companies">
              View companies
            </Link>
          </div>
        </EmptyState>
      </div>
    </>
  );
}
