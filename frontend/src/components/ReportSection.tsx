import { ApiError } from "../api/client";
import { useReport } from "../api/queries";
import { EmptyState, ErrorState, Loading, Notice, StatusBadge } from "./ui";

/** The stored report of one run (GET /analyses/{id}/report). Shown on the results and report tabs. */
export function ReportSection({ analysisId }: { analysisId: string }) {
  const report = useReport(analysisId, true);
  return (
    <section className="card" aria-labelledby="report">
      <h2 id="report">Report</h2>
      {report.isPending ? (
        <Loading />
      ) : report.isError ? (
        report.error instanceof ApiError && report.error.status === 404 ? (
          <EmptyState title="No report for this run">
            Reports are produced for scenario runs. Add a scenario in the Scenario Lab, or start an analysis
            with a preset scenario.
          </EmptyState>
        ) : (
          <ErrorState error={report.error} onRetry={() => void report.refetch()} />
        )
      ) : (
        <>
          <div className="row" style={{ marginBottom: "0.5rem" }}>
            <StatusBadge status={report.data.status} />
            {report.data.verification && (
              <span className="small muted">
                Numeric verification {report.data.verification.passed ? "passed" : "failed"} after{" "}
                {report.data.verification.attempts} attempt(s)
              </span>
            )}
          </div>
          <p>{report.data.summary}</p>
          {report.data.sections.map((s) => (
            <details key={s.title} open>
              <summary>{s.title}</summary>
              <p style={{ whiteSpace: "pre-wrap" }}>{s.body_md}</p>
            </details>
          ))}
          {report.data.verification && report.data.verification.mismatches.length > 0 && (
            <Notice tone="warn">Mismatches: {report.data.verification.mismatches.join("; ")}</Notice>
          )}
          {report.data.disclaimers.map((d) => (
            <p key={d} className="small muted">
              {d}
            </p>
          ))}
        </>
      )}
    </section>
  );
}
