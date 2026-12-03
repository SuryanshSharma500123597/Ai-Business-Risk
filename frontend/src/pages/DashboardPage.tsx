import { Link } from "react-router-dom";
import { useAllAnalyses, useCompanies, useHealth } from "../api/queries";
import { EmptyState, ErrorState, Loading, Notice, PageHead, ScoreBar, SeverityBadge, Stat, StatusBadge } from "../components/ui";
import { fmtDateTime, fmtScore } from "../lib/format";

export function DashboardPage() {
  const companies = useCompanies();
  const analyses = useAllAnalyses(companies.data?.items);
  const health = useHealth();

  if (companies.isPending) return <Loading label="Loading dashboard" />;
  if (companies.isError) return <ErrorState error={companies.error} onRetry={() => void companies.refetch()} />;

  const companyList = companies.data.items;
  const nameById = new Map(companyList.map((c) => [c.id, c.name]));
  const all = analyses.data ?? [];
  const sorted = [...all].sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? ""));
  const counts = new Map<string, number>();
  for (const a of all) counts.set(a.status, (counts.get(a.status) ?? 0) + 1);

  // Latest finished analysis per company with a composite score.
  const latest = new Map<string, (typeof all)[number]>();
  for (const a of sorted) {
    if (a.composite_score !== null && !latest.has(a.company_id)) latest.set(a.company_id, a);
  }

  return (
    <>
      <PageHead
        title="Dashboard"
        subtitle="Your companies and analyses at a glance."
        actions={
          <Link to="/companies" className="btn primary">
            Manage companies
          </Link>
        }
      />
      {health.data?.llm === "not_configured" && (
        <Notice tone="info">
          No LLM provider is configured on the server. Analyses still run on the deterministic engine; AI
          scenario translation is unavailable.
        </Notice>
      )}

      <div className="grid cols-4" style={{ marginBottom: "1rem" }}>
        <div className="card">
          <Stat label="Companies">{companies.data.total}</Stat>
        </div>
        <div className="card">
          <Stat label="Analyses">{analyses.isPending ? "…" : all.length}</Stat>
        </div>
        <div className="card">
          <Stat label="Completed">{counts.get("completed") ?? 0}</Stat>
        </div>
        <div className="card">
          <Stat label="Running / pending">{(counts.get("running") ?? 0) + (counts.get("pending") ?? 0)}</Stat>
        </div>
      </div>

      {companyList.length === 0 ? (
        <div className="card">
          <EmptyState title="No companies yet">
            <Link to="/companies">Generate a synthetic company</Link> to run your first analysis.
          </EmptyState>
        </div>
      ) : (
        <div className="grid cols-2">
          <section className="card" aria-labelledby="latest-scores">
            <h2 id="latest-scores">Latest composite risk by company</h2>
            {analyses.isPending ? (
              <Loading />
            ) : analyses.isError ? (
              <ErrorState error={analyses.error} onRetry={() => void analyses.refetch()} />
            ) : latest.size === 0 ? (
              <EmptyState title="No completed analyses yet">Open a company and start an analysis.</EmptyState>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Company</th>
                      <th>Score</th>
                      <th>Severity</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[...latest.values()].map((a) => (
                      <tr key={a.id}>
                        <td>
                          <Link to={`/analyses/${a.id}`}>{nameById.get(a.company_id) ?? "Unknown company"}</Link>
                        </td>
                        <td>
                          <div className="row">
                            <span className="num">{fmtScore(a.composite_score)}</span>
                            <ScoreBar score={a.composite_score} />
                          </div>
                        </td>
                        <td>
                          <SeverityBadge severity={a.severity} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card" aria-labelledby="recent-analyses">
            <h2 id="recent-analyses">Recent analyses</h2>
            {analyses.isPending ? (
              <Loading />
            ) : sorted.length === 0 ? (
              <EmptyState title="No analyses yet" />
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Company</th>
                      <th>Status</th>
                      <th>Started</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sorted.slice(0, 8).map((a) => (
                      <tr key={a.id}>
                        <td>
                          <Link to={`/analyses/${a.id}`}>{nameById.get(a.company_id) ?? "Unknown company"}</Link>
                        </td>
                        <td>
                          <StatusBadge status={a.status} />
                        </td>
                        <td className="small muted">{fmtDateTime(a.started_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}
    </>
  );
}
