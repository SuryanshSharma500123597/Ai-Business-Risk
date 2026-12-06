import { Link } from "react-router-dom";
import { useAllAnalyses, useCompanies, useHealth } from "../api/queries";
import type { AnalysisStatus } from "../api/types";
import { CompanyRiskTable, Severity } from "../components/CompanyRiskTable";
import { RiskBreakdown } from "../components/RiskBreakdown";
import { RiskDial } from "../components/RiskDial";
import { isComparable, isUndetermined, LimitedData, leftOut } from "../components/Coverage";
import { TopIndicators } from "../components/TopIndicators";
import { EmptyState, ErrorState, Loading, Notice, StatusBadge } from "../components/ui";
import { EM_DASH, fmtDay, fmtMoment, fmtScore, sectorLabel, severityTone, titleCase } from "../lib/format";
import "./dashboard.css";

const BANDS = ["Low", "Moderate", "High", "Critical"];

export function DashboardPage() {
  const companies = useCompanies();
  const analyses = useAllAnalyses(companies.data?.items);
  const health = useHealth();

  if (companies.isPending)
    return (
      <div className="dash fi">
        <Loading label="Loading dashboard" />
      </div>
    );
  if (companies.isError)
    return (
      <div className="dash fi">
        <ErrorState error={companies.error} onRetry={() => void companies.refetch()} />
      </div>
    );

  const companyList = companies.data.items;
  const byId = new Map(companyList.map((c) => [c.id, c]));
  const name = (a: AnalysisStatus) => byId.get(a.company_id)?.name ?? "Unknown company";
  const profile = (companyId: string) => {
    const c = byId.get(companyId);
    return c ? `${sectorLabel(c.sector)} · ${c.currency} · ${titleCase(c.data_origin)} data` : "";
  };
  const all = analyses.data ?? [];
  const sorted = [...all].sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? ""));
  const count = (...statuses: string[]) => all.filter((a) => statuses.includes(a.status)).length;
  /** A count is only shown once the analyses have really arrived. */
  const figure = (value: number) => (analyses.isSuccess ? value : analyses.isError ? EM_DASH : "…");

  // Latest finished analysis per company with a composite score.
  const latest = new Map<string, AnalysisStatus>();
  for (const a of sorted) {
    if (a.composite_score !== null && !latest.has(a.company_id)) latest.set(a.company_id, a);
  }
  const scored = [...latest.values()];
  const newest = sorted.find((a) => a.composite_score !== null);
  // "Highest" is only meaningful among scores known to have left nothing out.
  const highest = scored
    .filter((a) => isComparable(a.possible_range))
    .sort((a, b) => (b.composite_score ?? 0) - (a.composite_score ?? 0))[0];
  const mix = BANDS.map((band) => ({ band, count: scored.filter((a) => a.severity === band).length }));
  const undetermined = scored.filter((a) => isUndetermined(a.possible_range)).length;
  const incomplete = scored.filter((a) => (a.possible_range?.indicators_left_out ?? 0) > 0).length;

  const figures: [string, number | string, string?][] = [
    ["Companies", companies.data.total, analyses.isSuccess ? `${scored.length} scored` : undefined],
    ["Assessments", figure(all.length), "up to 50 per company"],
    ["Completed", figure(count("completed"))],
    ["In progress", figure(count("running", "pending"))],
  ];
  // Shown only when there is something to act on.
  if (count("needs_review") > 0) figures.push(["Needs review", count("needs_review")]);
  if (count("failed") > 0) figures.push(["Failed", count("failed")]);

  return (
    <div className="dash fi">
      <header className="dash-head">
        <div>
          <div className="crumbs">Workspace / Dashboard</div>
          <h1>Dashboard</h1>
          <p>Composite risk runs from 0 to 100. Higher means more risk.</p>
        </div>
        <div className="dash-actions">
          <Link to="/history" className="btn">
            Assessment history
          </Link>
          <Link to="/companies" className="btn primary">
            Manage companies
          </Link>
        </div>
      </header>
      {health.data?.llm === "not_configured" && (
        <p className="system-line">
          No LLM provider is configured on the server. Analyses still run on the deterministic engine; AI scenario
          translation is unavailable.
        </p>
      )}
      {health.isError || (health.data && health.data.status !== "ok") ? (
        <Notice tone="warn">The server reports a problem. Figures shown may be incomplete.</Notice>
      ) : null}

      {companyList.length === 0 ? (
        <div className="panel">
          <EmptyState title="No companies yet">
            <Link to="/companies">Generate a synthetic company</Link> to run your first analysis.
          </EmptyState>
        </div>
      ) : (
        <>
          <div className="overview">
            <dl>
              {figures.map(([label, value, note]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd>{value}</dd>
                  {note && <dd className="note">{note}</dd>}
                </div>
              ))}
            </dl>
            {scored.length > 0 && (
              <div className="mix">
                <h2>Companies by severity</h2>
                <div className="mix-bar" aria-hidden="true">
                  {mix
                    .filter((m) => m.count > 0)
                    .map((m) => (
                      <span key={m.band} className={severityTone(m.band)} style={{ flexGrow: m.count }} />
                    ))}
                </div>
                {(undetermined > 0 || incomplete > 0) && (
                  <p className="footnote">
                    {incomplete} on incomplete data; {undetermined} with no category assigned.
                  </p>
                )}
                <ul>
                  {mix.map((m) => (
                    <li key={m.band} className={`${severityTone(m.band)} ${m.count === 0 ? "none" : ""}`}>
                      {m.band} <strong>{m.count}</strong>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          {analyses.isPending ? (
            <Loading label="Loading assessments" />
          ) : analyses.isError ? (
            <ErrorState error={analyses.error} onRetry={() => void analyses.refetch()} />
          ) : (
            <>
              {!newest ? (
                <div className="panel">
                  <EmptyState title="No completed analyses yet">Open a company and start an analysis.</EmptyState>
                </div>
              ) : (
                <>
                  <section className="hero-panel" aria-labelledby="latest-assessment">
                    <div className="hero-summary">
                      <h2 id="latest-assessment">Latest assessment</h2>
                      <p className="hero-company">{name(newest)}</p>
                      <p className="hero-profile">{profile(newest.company_id)}</p>
                      <RiskDial score={newest.composite_score} severity={newest.severity} />
                      <p className="hero-status">
                        <Severity value={newest.severity} range={newest.possible_range} />
                        {newest.status === "needs_review" && <StatusBadge status={newest.status} />}
                        <LimitedData count={leftOut(newest)} range={newest.possible_range} />
                      </p>
                      <p className="hero-date">{fmtMoment(newest.started_at)}</p>
                      <div className="hero-actions">
                        <Link to={`/analyses/${newest.id}`}>View results</Link>
                        <Link to={`/analyses/${newest.id}/report`}>Report</Link>
                      </div>
                    </div>
                    <div className="hero-profile-chart">
                      <RiskBreakdown analysisId={newest.id} />
                    </div>
                  </section>

                  <section aria-labelledby="company-risk">
                    <div className="section-head">
                      <div>
                        <h2 id="company-risk">Company risk</h2>
                        <p>Latest scored assessment of each company</p>
                      </div>
                    </div>
                    {companies.data.total > scored.length && (
                      <p className="footnote above">
                        {companies.data.total - scored.length} of {companies.data.total} companies have no scored
                        assessment and are not listed. <Link to="/companies">View all companies</Link>
                      </p>
                    )}
                    <CompanyRiskTable
                      items={scored.map((a) => ({
                        companyId: a.company_id,
                        analysisId: a.id,
                        name: name(a),
                        profile: profile(a.company_id),
                        score: a.composite_score as number,
                        severity: a.severity,
                        startedAt: a.started_at,
                        missingHistory: leftOut(a),
                        range: a.possible_range,
                      }))}
                    />
                  </section>
                </>
              )}

              {!highest && scored.length > 0 && (
                <p className="footnote">
                  No company has a score from complete data, so none is singled out as the highest.
                </p>
              )}
              <div className={highest ? "split" : undefined}>
                {highest && <TopIndicators
                    analysisId={highest.id}
                    companyName={name(highest)}
                    registryVersion={highest.registry_version}
                  />}
                <section aria-labelledby="recent-analyses">
                  <div className="section-head">
                    <div>
                      <h2 id="recent-analyses">Recent activity</h2>
                      <p>Newest assessments first</p>
                    </div>
                    <Link to="/history">Full history</Link>
                  </div>
                  {sorted.length === 0 ? (
                    <EmptyState title="No analyses yet" />
                  ) : (
                    <ol className="activity">
                      {sorted.slice(0, 6).map((a) => (
                        <li key={a.id} className={severityTone(a.severity)}>
                          <div>
                            <Link to={`/analyses/${a.id}`}>{name(a)}</Link>
                            <span>
                              {fmtDay(a.started_at)}
                              {a.status !== "completed" && <StatusBadge status={a.status} />}
                              {a.status === "completed" && " · Completed"}
                            </span>
                          </div>
                          <strong>
                            {a.composite_score === null ? EM_DASH : fmtScore(a.composite_score)}
                            <small>{a.severity ?? (isUndetermined(a.possible_range) ? "Not determined" : "")}</small>
                            <LimitedData count={leftOut(a)} range={a.possible_range} />
                          </strong>
                        </li>
                      ))}
                    </ol>
                  )}
                </section>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
