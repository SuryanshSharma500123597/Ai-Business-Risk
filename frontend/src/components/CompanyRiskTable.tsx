import { Fragment, useState } from "react";
import { Link } from "react-router-dom";
import { useRisks } from "../api/queries";
import { fmtDay, fmtScore, severityTone, titleCase } from "../lib/format";
import type { PossibleRange } from "../api/types";
import { isComparable, isUndetermined, LimitedData } from "./Coverage";
import { EmptyState, ErrorState, Loading } from "./ui";

export interface CompanyRisk {
  companyId: string;
  analysisId: string;
  name: string;
  /** Sector, currency and data origin as stored for the company. */
  profile: string;
  score: number;
  severity: string | null;
  startedAt: string | null;
  missingHistory?: number | null;
  range?: PossibleRange | null;
}

type SortKey = "name" | "score" | "startedAt";
const ORDER = ["Critical", "High", "Moderate", "Low"];
const UNDETERMINED = "undetermined";

function compare(a: CompanyRisk, b: CompanyRisk, key: SortKey): number {
  if (key === "score") return a.score - b.score;
  return (a[key] ?? "").localeCompare(b[key] ?? "");
}

export function Severity({ value, range }: { value: string | null; range?: PossibleRange | null }) {
  const label = value ?? (isUndetermined(range) ? "Not determined" : "Not rated");
  return <span className={`sev ${severityTone(value)}`}>{label}</span>;
}

/** The expanded row: that company's own latest run, loaded only when opened. */
function RowDetail({ item }: { item: CompanyRisk }) {
  const risks = useRisks(item.analysisId, true);
  const dimensions = Object.entries(risks.data?.dimensions ?? {}).sort((a, b) => b[1].score - a[1].score);
  return (
    <div className="row-detail">
      {risks.isPending ? (
        <Loading label="Loading dimensions" />
      ) : risks.isError ? (
        <ErrorState error={risks.error} compact />
      ) : dimensions.length === 0 ? (
        <p className="muted">No dimension scores are stored for this run.</p>
      ) : (
        <ul className="minis">
          {dimensions.map(([name, d]) => (
            <li key={name} className={severityTone(d.severity)}>
              <span>{titleCase(name)}</span>
              <strong>{fmtScore(d.score)}</strong>
              <i aria-hidden="true">
                <b style={{ width: `${Math.max(0, Math.min(100, d.score))}%` }} />
              </i>
              <span className="sr-only">{d.severity || "category not determined"}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="row-links">
        <Link to={`/analyses/${item.analysisId}`}>Open assessment</Link>
        <Link to={`/companies/${item.companyId}`}>Company profile</Link>
      </p>
    </div>
  );
}

/** Latest scored assessment of each company: searchable, filterable, sortable, expandable. */
export function CompanyRiskTable({ items }: { items: CompanyRisk[] }) {
  const [sort, setSort] = useState<{ key: SortKey; ascending: boolean }>({ key: "score", ascending: false });
  const [query, setQuery] = useState("");
  const [severity, setSeverity] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const bands = ORDER.map((band) => ({ band, count: items.filter((i) => i.severity === band).length })).filter(
    (b) => b.count > 0,
  );
  const undetermined = items.filter((i) => isUndetermined(i.range)).length;
  const filtered = Boolean(query || severity);
  const matching = items.filter(
    (i) =>
      i.name.toLowerCase().includes(query.trim().toLowerCase()) &&
      (!severity || (severity === UNDETERMINED ? isUndetermined(i.range) : i.severity === severity)),
  );
  const order = (a: CompanyRisk, b: CompanyRisk) => compare(a, b, sort.key) * (sort.ascending ? 1 : -1);
  // Only scores known to be complete are ranked against each other; the rest are listed by name.
  const ranked = matching.filter((i) => isComparable(i.range)).sort(order);
  const unranked = matching
    .filter((i) => !isComparable(i.range))
    .sort((a, b) => (sort.key === "score" ? compare(a, b, "name") : order(a, b)));
  const shown = [...ranked, ...unranked];

  const header = (key: SortKey, label: string, className?: string) => (
    <th
      scope="col"
      className={className}
      aria-sort={sort.key === key ? (sort.ascending ? "ascending" : "descending") : "none"}
    >
      <button
        type="button"
        className="sort"
        onClick={() => setSort({ key, ascending: sort.key === key ? !sort.ascending : key === "name" })}
      >
        {label}
        <span aria-hidden="true">{sort.key === key ? (sort.ascending ? "↑" : "↓") : ""}</span>
      </button>
    </th>
  );

  const chip = (value: string, label: string, count: number) => (
    <button
      key={label}
      type="button"
      className={`chip ${severityTone(value)}`}
      aria-pressed={severity === value}
      onClick={() => setSeverity(value)}
    >
      {label} <span>{count}</span>
    </button>
  );

  return (
    <div className="panel">
      <p className="sr-only" role="status">
        {shown.length} of {items.length} companies shown
      </p>
      <div className="toolbar">
        <div className="chips" role="group" aria-label="Filter by severity">
          {chip("", "All", items.length)}
          {bands.map((b) => chip(b.band, b.band, b.count))}
          {undetermined > 0 && chip(UNDETERMINED, "Not determined", undetermined)}
        </div>
        <div className="toolbar-end">
          {filtered && (
            <button
              type="button"
              className="link-button"
              onClick={() => {
                setQuery("");
                setSeverity("");
              }}
            >
              Reset
            </button>
          )}
          <input
            type="search"
            aria-label="Search companies"
            placeholder="Search companies"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      </div>
      {shown.length === 0 ? (
        <EmptyState title="No companies match these filters" />
      ) : (
        <div className="table-wrap">
          <table className="grid-table">
            <thead>
              <tr>
                {header("name", "Company")}
                {header("score", "Score", "num")}
                <th scope="col" className="wide-only">
                  0 to 100
                </th>
                <th scope="col" className="wide-only">
                  Severity
                </th>
                {header("startedAt", "Assessed", "wide-only num")}
                <th scope="col" className="toggle-col">
                  <span className="sr-only">Details</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {shown.map((i) => {
                const expanded = open === i.analysisId;
                return (
                  <Fragment key={i.analysisId}>
                    {i === unranked[0] && (
                      <tr className="group">
                        <th colSpan={6} scope="colgroup">
                          Not ranked: incomplete data, or completeness not recorded
                        </th>
                      </tr>
                    )}
                    <tr className={expanded ? "open" : undefined}>
                      <td>
                        <Link className="primary-link" to={`/analyses/${i.analysisId}`}>
                          {i.name}
                        </Link>
                        <span className="sub">{i.profile}</span>
                      </td>
                      <td className="num figure">
                        {fmtScore(i.score)}
                        <LimitedData count={i.missingHistory} range={i.range} />
                        <span className="phone-only">
                          <Severity value={i.severity} range={i.range} />
                        </span>
                      </td>
                      <td className="wide-only">
                        <span className={`track ${severityTone(i.severity)}`} aria-hidden="true">
                          <span style={{ left: `${Math.max(0, Math.min(100, i.score))}%` }} />
                        </span>
                      </td>
                      <td className="wide-only">
                        <Severity value={i.severity} range={i.range} />
                      </td>
                      <td className="wide-only num muted">{fmtDay(i.startedAt)}</td>
                      <td className="toggle-col">
                        <button
                          type="button"
                          className="chevron"
                          aria-expanded={expanded}
                          aria-label={`Dimensions of ${i.name}`}
                          onClick={() => setOpen(expanded ? null : i.analysisId)}
                        />
                      </td>
                    </tr>
                    {expanded && (
                      <tr className="detail">
                        <td colSpan={6}>
                          <RowDetail item={i} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
