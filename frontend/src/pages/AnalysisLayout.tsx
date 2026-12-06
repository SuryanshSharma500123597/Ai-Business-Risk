import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useOutletContext, useParams } from "react-router-dom";
import { useAnalysis, useCancelAnalysis, useCompany, isActive } from "../api/queries";
import type { AnalysisStatus } from "../api/types";
import { RunProgress } from "../components/RunProgress";
import { ErrorState, Loading, Notice, PageHead, StatusBadge } from "../components/ui";
import { fmtDateTime, fmtDuration } from "../lib/format";

export interface AnalysisContext {
  analysis: AnalysisStatus;
  analysisId: string;
}

export function useAnalysisContext(): AnalysisContext {
  return useOutletContext<AnalysisContext>();
}

function ElapsedTime({ startedAt }: { startedAt: string | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  if (!startedAt) return <>starting</>;
  const seconds = Math.max(0, Math.round((now - new Date(startedAt).getTime()) / 1000));
  return <>{seconds}s elapsed</>;
}

export function AnalysisLayout() {
  const { analysisId } = useParams();
  const analysis = useAnalysis(analysisId);
  const company = useCompany(analysis.data?.company_id);
  const cancel = useCancelAnalysis(analysisId ?? "");

  if (analysis.isPending) return <Loading label="Loading analysis" />;
  if (analysis.isError) return <ErrorState error={analysis.error} onRetry={() => void analysis.refetch()} />;

  const a = analysis.data;
  const active = isActive(a.status);
  const tab = (to: string, label: string, end = false) => (
    <NavLink to={to} end={end}>
      {label}
    </NavLink>
  );

  return (
    <>
      <PageHead
        breadcrumbs={
          <>
            <Link to="/companies">Companies</Link> /{" "}
            <Link to={`/companies/${a.company_id}`}>{company.data?.name ?? "Company"}</Link>
          </>
        }
        title="Analysis"
        subtitle={
          <span className="row">
            <StatusBadge status={a.status} />
            <span className="small">
              Started {fmtDateTime(a.started_at)}
              {a.finished_at ? ` · took ${fmtDuration(a.started_at, a.finished_at)}` : ""}
            </span>
          </span>
        }
        actions={
          active && (
            <button
              type="button"
              className="btn danger"
              disabled={cancel.isPending}
              onClick={() => {
                if (window.confirm("Cancel this analysis?")) cancel.mutate();
              }}
            >
              {cancel.isPending ? "Cancelling…" : "Cancel analysis"}
            </button>
          )
        }
      />

      {cancel.isError && <ErrorState error={cancel.error} compact />}

      {active && (
        <div className="card" role="status" aria-live="polite" aria-label="Analysis progress">
          <div className="row">
            <span className="spinner" aria-hidden="true" />
            <strong>{a.status === "pending" ? "Queued" : "Running"}</strong>
            <span className="muted">
              <ElapsedTime startedAt={a.started_at} />. Checking the server every 2 seconds.
            </span>
          </div>
          <RunProgress key={a.id} analysisId={a.id} />
          {a.pending_scenario_id ? (
            <p style={{ margin: "0.6rem 0 0" }}>
              The run is paused: an AI-translated scenario is waiting for your confirmation.{" "}
              <Link to="scenarios">Review it in the Scenario Lab</Link>.
            </p>
          ) : (
            <p className="small muted" style={{ margin: "0.6rem 0 0" }}>
              The server records agent steps when a run finishes or pauses, so step-level detail appears on the
              Trace tab afterwards.
            </p>
          )}
        </div>
      )}

      {a.status === "failed" && (
        <Notice tone="error">
          The analysis failed
          {a.error && typeof a.error["message"] === "string" ? `: ${a.error["message"]}` : "."}
          {a.error && typeof a.error["code"] === "string" ? ` (${a.error["code"]})` : ""}
        </Notice>
      )}
      {a.status === "cancelled" && <Notice tone="warn">This analysis was cancelled; it has no results.</Notice>}
      {a.status === "needs_review" && (
        <Notice tone="warn">
          This run is flagged for human review. A review trigger was met (for example a very high composite
          score, several guardrail events, or low data coverage), or a guardrail could not verify every
          number. The scores are still the deterministic engine’s output; the Trace tab’s guardrail events
          give the exact reason.
        </Notice>
      )}

      <nav className="tabs" aria-label="Analysis sections">
        {tab(".", "Risk results", true)}
        {tab("explanations", "Explanations")}
        {tab("scenarios", "Scenario lab")}
        {tab("stress", "Stress testing")}
        {tab("trace", "Trace")}
        {tab("report", "Report")}
      </nav>

      <Outlet context={{ analysis: a, analysisId: a.id } satisfies AnalysisContext} />
    </>
  );
}
