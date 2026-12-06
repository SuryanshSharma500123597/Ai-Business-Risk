import { useCompany, useMitigations, useRisks, hasResults } from "../api/queries";
import { CoverageNotice, Category, rangeText } from "../components/Coverage";
import { PeriodLengthNotice } from "../components/PeriodLengthNotice";
import { ReportSection } from "../components/ReportSection";
import { EmptyState, ErrorState, Loading } from "../components/ui";
import { fmtDateTime, fmtScore, titleCase } from "../lib/format";
import { useAnalysisContext } from "./AnalysisLayout";

/** A printable page of what the API already stores for a run. Printing is the browser's own. */
function ReportDocument() {
  const { analysis, analysisId } = useAnalysisContext();
  const company = useCompany(analysis.company_id);
  const risks = useRisks(analysisId, true);
  const mitigations = useMitigations(analysisId, true);

  if (risks.isPending) return <Loading label="Loading report" />;
  if (risks.isError) return <ErrorState error={risks.error} onRetry={() => void risks.refetch()} />;
  const r = risks.data;
  const dims = Object.entries(r.dimensions).sort((a, b) => b[1].score - a[1].score);

  return (
    <>
      <div className="row between no-print" style={{ marginBottom: "0.75rem" }}>
        <span className="small muted">Use your browser’s print dialog to print or save this page.</span>
        <button type="button" className="btn" onClick={() => window.print()}>
          Print report
        </button>
      </div>
      <PeriodLengthNotice />
      <CoverageNotice coverage={r.coverage} range={r.composite.possible_range} />
      <section className="card" aria-labelledby="report-summary">
        <h2 id="report-summary">Assessment summary: {company.data?.name ?? "Company"}</h2>
        <p>
          Composite risk score <strong>{fmtScore(r.composite.score)}</strong> out of 100{" "}
          <Category severity={r.composite.severity} range={r.composite.possible_range} />
          {r.composite.possible_range && r.composite.possible_range.indicators_left_out > 0 && (
            <span className="small"> {rangeText(r.composite.possible_range)}.</span>
          )}
        </p>
        <p className="small muted">
          Started {fmtDateTime(analysis.started_at)}. Engine {analysis.engine_version ?? "not recorded"}, weights{" "}
          {r.composite.weights_version}. Higher scores mean more risk. Decision support, not financial advice.
        </p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Dimension</th>
                <th className="num">Score</th>
                <th>Severity</th>
              </tr>
            </thead>
            <tbody>
              {dims.map(([name, d]) => (
                <tr key={name}>
                  <td>{titleCase(name)}</td>
                  <td className="num">
                    {fmtScore(d.score)}
                    {d.possible_range && d.possible_range.indicators_left_out > 0 && (
                      <small className="limited-data">{rangeText(d.possible_range)}</small>
                    )}
                  </td>
                  <td>
                    <Category severity={d.severity} range={d.possible_range} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <ReportSection analysisId={analysisId} />
      {mitigations.isError && <ErrorState error={mitigations.error} compact />}
      {(mitigations.data?.items?.length ?? 0) > 0 && (
        <section className="card" aria-labelledby="report-actions">
          <h2 id="report-actions">Mitigation candidates</h2>
          <ul>
            {mitigations.data?.items.map((m) => (
              <li key={m.id}>
                <strong>{m.action}</strong>. {m.expected_effect}
              </li>
            ))}
          </ul>
          <p className="small muted">Library-grounded suggestions, not financial advice.</p>
        </section>
      )}
    </>
  );
}

export function ReportPage() {
  const { analysis } = useAnalysisContext();
  if (!hasResults(analysis.status)) {
    return <EmptyState title="No report yet">A report needs a finished assessment.</EmptyState>;
  }
  return <ReportDocument />;
}
