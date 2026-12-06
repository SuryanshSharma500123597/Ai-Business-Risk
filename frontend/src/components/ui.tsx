import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ApiError, describeError } from "../api/client";
import { fmtScore, scoreTone, severityTone, titleCase } from "../lib/format";

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="state" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      {label}…
      <span className="skeleton" aria-hidden="true">
        <i />
        <i />
        <i />
      </span>
    </div>
  );
}

/** A client error (4xx) will not change on retry; network and server errors may. */
export function isRetryable(error: unknown): boolean {
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
    return error.status === 408 || error.status === 429;
  }
  return true;
}

/**
 * An error with a way forward: Retry only when retrying can help, plus links back to places that
 * exist. ``compact`` is for inline errors shown next to the control that caused them.
 */
export function ErrorState({
  error,
  onRetry,
  compact = false,
}: {
  error: unknown;
  onRetry?: () => void;
  compact?: boolean;
}) {
  const missing = error instanceof ApiError && (error.status === 404 || error.status === 403);
  return (
    <div className="state error" role="alert">
      <div>{describeError(error)}</div>
      {missing && !compact && (
        <div className="small" style={{ marginTop: "0.25rem" }}>
          It may have been deleted, or it belongs to another account.
        </div>
      )}
      {!compact && (
        <div className="row" style={{ marginTop: "0.6rem" }}>
          {onRetry && isRetryable(error) && (
            <button type="button" className="btn small" onClick={onRetry}>
              Retry
            </button>
          )}
          <Link className="btn small" to="/">
            Go to dashboard
          </Link>
          <Link className="btn small" to="/companies">
            View companies
          </Link>
        </div>
      )}
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="state">
      <strong>{title}</strong>
      {children && <div style={{ marginTop: "0.35rem" }}>{children}</div>}
    </div>
  );
}

export function Notice({
  tone = "info",
  children,
}: {
  tone?: "info" | "warn" | "error";
  children: ReactNode;
}) {
  return (
    <div className={`state ${tone}`} role={tone === "error" ? "alert" : "note"} style={{ marginBottom: "1rem" }}>
      {children}
    </div>
  );
}

export function SeverityBadge({ severity }: { severity: string | null | undefined }) {
  return <span className={`badge ${severityTone(severity)}`}>{severity ?? "n/a"}</span>;
}

const STATUS_TONE: Record<string, string> = {
  completed: "low",
  running: "info",
  pending: "info",
  needs_review: "moderate",
  failed: "critical",
  cancelled: "",
  awaiting_confirmation: "moderate",
  validated: "low",
  confirmed: "low",
  breached: "critical",
  not_breached: "low",
  unevaluable: "",
  ok: "low",
  error: "critical",
  degraded: "moderate",
  verified: "low",
  unverified: "moderate",
};

export function StatusBadge({ status }: { status: string }) {
  return <span className={`badge ${STATUS_TONE[status] ?? ""}`}>{titleCase(status)}</span>;
}

export function ScoreBar({ score }: { score: number | null | undefined }) {
  const tone = scoreTone(score);
  const width = score === null || score === undefined ? 0 : Math.max(0, Math.min(100, score));
  return (
    <div className={`bar ${tone}`} role="img" aria-label={`Risk score ${fmtScore(score)} out of 100`}>
      <span style={{ width: `${width}%` }} />
    </div>
  );
}

export function Stat({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="stat">
      <span className="label">{label}</span>
      <span className="value">{children}</span>
    </div>
  );
}

export function PageHead({
  title,
  subtitle,
  breadcrumbs,
  actions,
}: {
  title: string;
  subtitle?: ReactNode;
  breadcrumbs?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="page-head">
      <div>
        {breadcrumbs && <div className="breadcrumbs">{breadcrumbs}</div>}
        <h1>{title}</h1>
        {subtitle && <div className="muted">{subtitle}</div>}
      </div>
      {actions && <div className="row">{actions}</div>}
    </div>
  );
}
